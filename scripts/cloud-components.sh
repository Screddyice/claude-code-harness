#!/usr/bin/env bash
# The pieces every cloud harness installs, whichever agent the box is for. The Claude, Codex and
# Cursor bootstraps each write their own instructions, then run this with their host name:
#
#   bash ~/.local/share/claude-code-harness/scripts/cloud-components.sh claude|codex|cursor [skill ...]
#
# 1. Skills: /consult (this repo) and operational-lessons (smart-agents), linked into
#    ~/.claude/skills, ~/.agents/skills, ~/.codex/skills and ~/.cursor/skills.
# 2. smart-agents corpus_search: the Claude plugin when the claude CLI is present; for Codex,
#    smart-agents' own examples/codex-cloud-install.sh; Cursor loads it as an account plugin.
# 3. Token tracking: Token Monitor's cloud collector at the commit pinned in
#    config/cloud-pins.env, which hooks Claude's Stop and SessionEnd; Codex gets the same report
#    command as its Stop hook.
# 4. PR challenge: scripts/register-push-challenge.py adds the push-challenge hook for the host.
#
# No secret is read or written here. The corpus token and the Token Monitor hub secret come from
# the platform's secret store, as smart-agents and Token Monitor document. Each step reports and
# carries on when it fails; the script exits 1 at the end if any step failed.
set -uo pipefail

host="${1:-}"
case "$host" in
  claude|codex|cursor) ;;
  *) echo "usage: cloud-components.sh claude|codex|cursor [skill ...]" >&2; exit 2 ;;
esac

here="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck source=../config/cloud-pins.env
. "$here/config/cloud-pins.env"
share="$HOME/.local/share"
failed=""
note() { echo "cloud-components: $*" >&2; }
step_failed() { note "$1 failed"; failed="$failed $1"; }

skill_dirs=("$HOME/.claude/skills" "$HOME/.agents/skills" "$HOME/.codex/skills" "$HOME/.cursor/skills")
link_skill() {
  local skill="$1" d
  for d in "${skill_dirs[@]}"; do
    mkdir -p "$d" && ln -sfn "$skill" "$d/$(basename "$skill")"
  done
}

fetch_pinned() {
  # fetch_pinned <url> <dir> <commit>
  local url="$1" dir="$2" commit="$3"
  if [ ! -d "$dir/.git" ]; then
    rm -rf "$dir"
    git clone -q --filter=blob:none "$url" "$dir" || return 1
  fi
  git -C "$dir" fetch -q origin "$commit" 2>/dev/null || true
  # A local branch at the pin whose upstream is itself, so an installer that runs
  # `git pull --ff-only` (smart-agents' Codex installer does) succeeds and stays on the pin.
  # Staying put is the point: only pinned components come through here; the harness itself
  # is cloned by cloud-bootstrap.sh and follows its ref.
  git -C "$dir" checkout -q -B cloud-pin "$commit" || return 1
  git -C "$dir" config branch.cloud-pin.remote .
  git -C "$dir" config branch.cloud-pin.merge refs/heads/cloud-pin
}

writable_target() {
  # True when this user can write the path: the path itself if it exists, else its parent.
  if [ -e "$1" ]; then [ -w "$1" ]; else [ -w "$(dirname "$1")" ]; fi
}

prepare_token_paths() {
  # Token Monitor's collector installs into /opt and /usr/local/bin. A cloud box often runs
  # as an ordinary user with passwordless sudo: make those two paths with sudo, owned by this
  # user, so the collector itself runs as the user and writes this user's hooks.
  local dir="${TOKEN_MONITOR_INSTALL_DIR:-/opt/token-monitor}"
  local report="${TOKEN_MONITOR_REPORT:-/usr/local/bin/token-hub-report}"
  local owner; owner="$(id -u):$(id -g)"
  [ "$(id -u)" = 0 ] && return 0
  if writable_target "$dir" && writable_target "$report"; then
    return 0
  fi
  if ! command -v sudo >/dev/null 2>&1 || ! sudo -n true 2>/dev/null; then
    note "not root and no passwordless sudo; cannot write $dir"
    return 1
  fi
  sudo -n mkdir -p "$dir" "$(dirname "$report")" \
    && sudo -n chown "$owner" "$dir" \
    && sudo -n touch "$report" \
    && sudo -n chown "$owner" "$report"
}

# 1. Skills: /consult and any extra names given after the host, from this checkout.
for name in consult "${@:2}"; do
  case "$name" in
    *[!a-z0-9-]*|"") note "refusing skill name '$name'"; failed="$failed skill:$name"; continue ;;
  esac
  if [ -f "$here/skills/$name/SKILL.md" ]; then
    link_skill "$here/skills/$name"
  else
    step_failed "skill:$name"
  fi
done

sa_dir="$share/smart-agents"
if fetch_pinned "${SMART_AGENTS_REPO:-https://github.com/Screddyice/smart-agents.git}" "$sa_dir" "$SMART_AGENTS_COMMIT"; then
  link_skill "$sa_dir/plugin/skills/operational-lessons"
else
  step_failed smart-agents-clone
fi

# 2. smart-agents corpus_search.
if [ -n "${CLOUD_SKIP_PLUGINS:-}" ]; then
  note "smart-agents plugin step skipped (CLOUD_SKIP_PLUGINS is set)"
else
case "$host" in
  claude)
    if command -v claude >/dev/null 2>&1; then
      { claude plugin marketplace add Screddyice/smart-agents >/dev/null 2>&1 || true; } \
        && claude plugin install smart-agents@smart-agents >/dev/null 2>&1 \
        || step_failed smart-agents-plugin
    else
      note "claude CLI not found; smart-agents comes from the account's claude.ai plugins"
    fi
    ;;
  codex)
    if [ -f "$sa_dir/examples/codex-cloud-install.sh" ]; then
      SMART_AGENTS_DIR="$sa_dir" bash "$sa_dir/examples/codex-cloud-install.sh" >&2 \
        || step_failed smart-agents-codex
    fi
    ;;
  cursor)
    note "Cursor loads smart-agents as an account plugin (Plugins, Screddyice/smart-agents)"
    ;;
esac
fi

# 3. Token tracking.
if [ -n "${CLOUD_SKIP_TOKEN_MONITOR:-}" ]; then
  note "token monitor skipped (CLOUD_SKIP_TOKEN_MONITOR is set)"
else
  collector="${TOKEN_MONITOR_COLLECTOR_URL:-https://raw.githubusercontent.com/Screddyice/token-monitor/$TOKEN_MONITOR_COMMIT/scripts/cloud/cloud-session-collector.sh}"
  if prepare_token_paths && curl -fsSL "$collector" | bash -s -- "$TOKEN_MONITOR_COMMIT" >&2 \
      && command -v token-hub-report >/dev/null 2>&1; then
    if [ "$host" = codex ]; then
      python3 - "$HOME/.codex/hooks.json" <<'PY' || step_failed token-monitor-codex-hook
import json, sys
from pathlib import Path
path = Path(sys.argv[1])
data = json.loads(path.read_text()) if path.exists() and path.read_text().strip() else {}
groups = data.setdefault("hooks", {}).setdefault("Stop", [])
cmd = "token-hub-report codex"
if not any(h.get("command") == cmd for g in groups for h in g.get("hooks", [])):
    groups.append({"hooks": [{"type": "command", "command": cmd, "timeout": 30}]})
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n")
PY
    fi
  else
    step_failed token-monitor
  fi
fi

# 4. PR challenge: the first `gh pr create` of each commit stops once with Shawn's challenge prompt.
if [ -n "${CLOUD_SKIP_PR_CHALLENGE:-}" ]; then
  note "PR challenge skipped (CLOUD_SKIP_PR_CHALLENGE is set)"
else
  case "$host" in
    claude) pc_file="${CLAUDE_CONFIG_DIR:-$HOME/.claude}/settings.json" ;;
    codex) pc_file="${CODEX_HOME:-$HOME/.codex}/hooks.json" ;;
    cursor) pc_file="$HOME/.cursor/hooks.json" ;;
  esac
  python3 "$here/scripts/register-push-challenge.py" "$host" "$pc_file" >&2 || step_failed pr-challenge
fi

if [ -n "$failed" ]; then
  note "finished with failures:$failed"
  exit 1
fi
note "skills, smart-agents, token tracking and the PR challenge installed for $host"
