#!/usr/bin/env bash
# Tests scripts/cloud-bootstrap.sh, scripts/cloud-components.sh and scripts/managed-block.py with
# a throwaway HOME and stand-in source repos, so nothing touches the network or this machine.
set -euo pipefail

repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
fail() { echo "FAIL: $*" >&2; exit 1; }
commit_all() { git -C "$1" -c user.email=test@example.invalid -c user.name=test commit -q "${@:2}"; }

src="$tmp/src"
mkdir -p "$src/skills" "$src/scripts" "$src/examples" "$src/config"
cp -R "$repo/skills/consult" "$repo/skills/madr" "$src/skills/"
cp "$repo/scripts/cloud-skills.sh" "$repo/scripts/managed-block.py" \
  "$repo/scripts/cloud-components.sh" "$src/scripts/"
cp "$repo/config/cloud-pins.env" "$src/config/"
cp "$repo/examples/CLAUDE.md.global.example" "$src/examples/"
git -C "$src" init -q -b main
git -C "$src" add -A
commit_all "$src" -m harness

# A stand-in smart-agents repo, pinned by commit like the real one.
sa="$tmp/smart-agents"
mkdir -p "$sa/plugin/skills/operational-lessons"
printf -- '---\nname: operational-lessons\n---\n' > "$sa/plugin/skills/operational-lessons/SKILL.md"
# Like smart-agents' real Codex installer, it pulls the checkout it is given.
mkdir -p "$sa/examples"
cat > "$sa/examples/codex-cloud-install.sh" <<'SA'
#!/usr/bin/env bash
set -euo pipefail
git -C "$SMART_AGENTS_DIR" pull -q --ff-only
touch "$HOME/.codex-corpus-installed"
SA
git -C "$sa" init -q -b main
git -C "$sa" add -A
commit_all "$sa" -m sa
export SMART_AGENTS_REPO="$sa"
SMART_AGENTS_COMMIT="$(git -C "$sa" rev-parse HEAD)"
export SMART_AGENTS_COMMIT

# A stand-in Token Monitor collector: it must receive the pin and puts token-hub-report on PATH.
mkdir -p "$tmp/bin"
export PATH="$tmp/bin:$PATH"
cat > "$tmp/collector.sh" <<COLLECTOR
#!/usr/bin/env bash
[ "\$1" = "\$TOKEN_MONITOR_COMMIT" ] || { echo "collector got pin '\$1'" >&2; exit 1; }
printf '#!/bin/sh\nexit 0\n' > "$tmp/bin/token-hub-report"
chmod +x "$tmp/bin/token-hub-report"
COLLECTOR
export TOKEN_MONITOR_COLLECTOR_URL="file://$tmp/collector.sh"
export TOKEN_MONITOR_COMMIT=test-pin
export TOKEN_MONITOR_INSTALL_DIR="$tmp/opt/token-monitor" TOKEN_MONITOR_REPORT="$tmp/opt/bin/token-hub-report"
mkdir -p "$tmp/opt/bin"
export CLOUD_SKIP_PLUGINS=1
export CLOUD_SKIP_PLG=1

export HOME="$tmp/home"
mkdir -p "$HOME/.claude"
unset CLAUDE_CONFIG_DIR
export CLOUD_SKILLS_REPO="$src"
printf 'my own note\n' > "$HOME/.claude/CLAUDE.md"

bash "$repo/scripts/cloud-bootstrap.sh" >"$tmp/out" 2>&1 || fail "bootstrap failed: $(cat "$tmp/out")"
md="$HOME/.claude/CLAUDE.md"
head -1 "$md" | grep -qx 'my own note' || fail "existing text was not kept at the top"
grep -q '<!-- claude-code-harness:managed:start -->' "$md" || fail "no start marker"
grep -q 'Current harness workflow' "$md" || fail "global instructions missing"
for d in .claude/skills .agents/skills .codex/skills .cursor/skills; do
  [ -L "$HOME/$d/consult" ] || fail "consult not linked in $d"
  [ -L "$HOME/$d/operational-lessons" ] || fail "operational-lessons not linked in $d"
done
[ -x "$tmp/bin/token-hub-report" ] || fail "token collector did not run"
[ ! -e "$HOME/.codex/hooks.json" ] || fail "Claude host wrote a Codex hook"
first="$(cat "$md")"

# A second run changes nothing.
bash "$repo/scripts/cloud-bootstrap.sh" >/dev/null 2>&1 || fail "second run failed"
[ "$(cat "$md")" = "$first" ] || fail "second run changed CLAUDE.md"
[ "$(grep -c 'managed:start' "$md")" -eq 1 ] || fail "block duplicated"

# A changed harness replaces only the block, and keeps text after it.
printf 'after the block\n' >> "$md"
printf '# Global Claude instructions v2\n' > "$src/examples/CLAUDE.md.global.example"
commit_all "$src" -am v2
bash "$repo/scripts/cloud-bootstrap.sh" >/dev/null 2>&1 || fail "update run failed"
grep -q 'instructions v2' "$md" || fail "block not refreshed"
if grep -q 'Current harness workflow' "$md"; then fail "old block left behind"; fi
grep -q 'my own note' "$md" || fail "text before the block lost"
grep -q 'after the block' "$md" || fail "text after the block lost"

# CLAUDE_CONFIG_DIR gets its own copy.
CLAUDE_CONFIG_DIR="$tmp/profile" bash "$repo/scripts/cloud-bootstrap.sh" >/dev/null 2>&1 \
  || fail "config-dir run failed"
grep -q 'instructions v2' "$tmp/profile/CLAUDE.md" || fail "CLAUDE_CONFIG_DIR not written"

# Extra skill names are linked too.
bash "$repo/scripts/cloud-bootstrap.sh" madr >/dev/null 2>&1 || fail "extra skill run failed"
[ -L "$HOME/.claude/skills/madr" ] || fail "extra skill not linked"

# The Codex host adds the token report as a Codex Stop hook, once.
components="$HOME/.local/share/claude-code-harness/scripts/cloud-components.sh"
for _ in 1 2; do
  bash "$components" codex >/dev/null 2>&1 || fail "codex components failed"
done
[ "$(grep -c 'token-hub-report codex' "$HOME/.codex/hooks.json")" -eq 1 ] \
  || fail "codex token hook missing or doubled"

# The Codex host runs smart-agents' Codex installer, whose git pull works on the pinned checkout.
CLOUD_SKIP_PLUGINS='' bash "$components" codex >"$tmp/out" 2>&1 || fail "codex smart-agents failed: $(cat "$tmp/out")"
[ -e "$HOME/.codex-corpus-installed" ] || fail "codex smart-agents installer did not run"
[ "$(git -C "$HOME/.local/share/smart-agents" rev-parse HEAD)" = "$SMART_AGENTS_COMMIT" ] \
  || fail "smart-agents moved off its pin"

if [ "$(id -u)" != 0 ]; then
# As a non-root user, the token folders are made with sudo and handed to that user.
ro="$tmp/ro"; mkdir -p "$ro/bin"; chmod 555 "$ro" "$ro/bin"
cat > "$tmp/bin/sudo" <<SUDO
#!/usr/bin/env bash
echo "sudo \$*" >> "$tmp/sudo.log"
[ "\$1" = -n ] && shift
chmod u+w "$ro" "$ro/bin"
"\$@"
SUDO
chmod +x "$tmp/bin/sudo"
TOKEN_MONITOR_INSTALL_DIR="$ro/token-monitor" TOKEN_MONITOR_REPORT="$ro/bin/token-hub-report" \
  bash "$components" cursor >"$tmp/out" 2>&1 || fail "non-root token step failed: $(cat "$tmp/out")"
[ -d "$ro/token-monitor" ] && [ -O "$ro/token-monitor" ] || fail "install dir not made for this user"
[ -f "$ro/bin/token-hub-report" ] && [ -O "$ro/bin/token-hub-report" ] || fail "report path not made for this user"
grep -q '^sudo -n ' "$tmp/sudo.log" || fail "sudo was not used without a prompt"
chmod -R u+w "$ro"

# An install dir left unwritable by an earlier run, inside a writable parent, still goes through sudo.
rw="$tmp/rw"; mkdir -p "$rw/token-monitor" "$rw/bin"; chmod 555 "$rw/token-monitor"; : > "$tmp/sudo.log"
cat > "$tmp/bin/sudo" <<SUDO
#!/usr/bin/env bash
echo "sudo \$*" >> "$tmp/sudo.log"
[ "\$1" = -n ] && shift
chmod u+w "$rw/token-monitor"
"\$@"
SUDO
TOKEN_MONITOR_INSTALL_DIR="$rw/token-monitor" TOKEN_MONITOR_REPORT="$rw/bin/token-hub-report" \
  bash "$components" cursor >"$tmp/out" 2>&1 || fail "existing unwritable dir run failed: $(cat "$tmp/out")"
grep -q '^sudo -n ' "$tmp/sudo.log" || fail "existing unwritable install dir skipped sudo"
[ -w "$rw/token-monitor" ] || fail "existing install dir not handed to this user"
rm -f "$tmp/bin/sudo"
else
# Root writes /opt itself (permission bits do not stop it), so the sudo cases above cannot run
# here; they run on the Mac. Root must never call sudo.
printf '#!/bin/sh\necho "sudo $*" >> "%s/sudo.log"\nexit 1\n' "$tmp" > "$tmp/bin/sudo"; chmod +x "$tmp/bin/sudo"
: > "$tmp/sudo.log"
TOKEN_MONITOR_INSTALL_DIR="$tmp/rootdir/token-monitor" TOKEN_MONITOR_REPORT="$tmp/rootdir/bin/token-hub-report" \
  bash "$components" cursor >"$tmp/out" 2>&1 || fail "root token step failed: $(cat "$tmp/out")"
[ ! -s "$tmp/sudo.log" ] || fail "root called sudo"
rm -f "$tmp/bin/sudo"
echo "SKIP non-root sudo cases (running as root)"
fi

# A failed collector is reported, not hidden.
rm -f "$tmp/bin/token-hub-report"
if TOKEN_MONITOR_COLLECTOR_URL="file://$tmp/missing.sh" bash "$components" cursor >"$tmp/out" 2>&1; then
  fail "missing collector did not fail"
fi
grep -q 'token-monitor failed' "$tmp/out" || fail "token failure not named"

# A start marker without an end marker is refused, not guessed at.
printf '<!-- x:managed:start -->\nhalf\n' > "$tmp/broken.md"
if python3 "$repo/scripts/managed-block.py" "$tmp/broken.md" x "$src/examples/CLAUDE.md.global.example" >/dev/null 2>&1; then
  fail "broken block was overwritten"
fi
grep -q '^half$' "$tmp/broken.md" || fail "broken file was changed"

# An unknown skill makes the bootstrap fail loudly.
if bash "$repo/scripts/cloud-bootstrap.sh" no-such-skill >/dev/null 2>&1; then
  fail "unknown skill did not fail"
fi

# PLG skills and Implegence PLG Push install from local stand-ins, with no Linear or review hook.
plg="$tmp/plgos-skills"
mkdir -p "$plg/skills/plg-lin"
printf -- '---\nname: plg-lin\n---\n' > "$plg/skills/plg-lin/SKILL.md"
cat > "$plg/install.sh" <<'PLG'
#!/usr/bin/env bash
set -euo pipefail
dest="${SKILLS_DIR:?}"
root="$(cd "$(dirname "$0")" && pwd)"
mkdir -p "$dest"
for skill in "$root"/skills/*; do
  [ -f "$skill/SKILL.md" ] || continue
  ln -sfn "$skill" "$dest/$(basename "$skill")"
done
PLG
chmod +x "$plg/install.sh"
git -C "$plg" init -q -b main
git -C "$plg" add -A
commit_all "$plg" -m plg
push="$tmp/plg-push"
mkdir -p "$push/src/cmem_push"
printf 'import sys\nsys.exit(0)\n' > "$push/src/cmem_push/__main__.py"
git -C "$push" init -q -b main
git -C "$push" add -A
commit_all "$push" -m push
CLOUD_SKIP_PLG='' PLG_SKILLS_REPO="$plg" PLG_PUSH_REPO="$push" \
  bash "$components" claude >"$tmp/out" 2>&1 || fail "PLG install failed: $(cat "$tmp/out")"
[ -L "$HOME/.claude/skills/plg-lin" ] || fail "plg-lin not linked"
[ -d "$HOME/.local/share/plg-push/.git" ] || fail "Implegence PLG Push not cloned"
if grep -R -q 'linear' "$HOME/.claude/settings.json" "$HOME/.codex/hooks.json" 2>/dev/null; then
  fail "a Linear hook was installed"
fi

# A reused cloud disk must refresh the existing PLG checkouts before reinstalling.
mkdir -p "$plg/skills/plg-consult"
printf -- '---\nname: plg-consult\n---\n' > "$plg/skills/plg-consult/SKILL.md"
git -C "$plg" add -A
commit_all "$plg" -m plg-update
printf 'updated\n' > "$push/UPDATED"
git -C "$push" add -A
commit_all "$push" -m push-update
CLOUD_SKIP_PLG='' PLG_SKILLS_REPO="$plg" PLG_PUSH_REPO="$push" \
  bash "$components" claude >"$tmp/out" 2>&1 || fail "PLG refresh failed: $(cat "$tmp/out")"
[ -L "$HOME/.claude/skills/plg-consult" ] || fail "refreshed PLG skills were not installed"
[ "$(git -C "$HOME/.local/share/plgos-skills" rev-parse HEAD)" = "$(git -C "$plg" rev-parse HEAD)" ] \
  || fail "plgos-skills checkout was not refreshed"
[ "$(git -C "$HOME/.local/share/plg-push" rev-parse HEAD)" = "$(git -C "$push" rev-parse HEAD)" ] \
  || fail "plg-push checkout was not refreshed"
[ -f "$HOME/.local/share/plg-push/UPDATED" ] || fail "plg-push refresh left the first clone in place"

echo "OK test-cloud-bootstrap"
