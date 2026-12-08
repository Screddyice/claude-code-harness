#!/usr/bin/env bash
# Put the current Claude harness on a fresh cloud machine (Claude cloud, Cursor cloud, Codex
# cloud). Paste one line into the environment's install or setup step:
#
#   curl -fsSL https://raw.githubusercontent.com/Screddyice/claude-code-harness/main/scripts/cloud-bootstrap.sh | bash
#
# It clones this public repo into ~/.local/share/claude-code-harness (or updates that clone),
# writes examples/CLAUDE.md.global.example into ~/.claude/CLAUDE.md between two marker lines,
# then runs scripts/cloud-components.sh: /consult and operational-lessons, the smart-agents
# corpus_search plugin, and Token Monitor's token tracking hook. Text outside the markers is
# kept, so running it again only refreshes the harness block. Skill names given as arguments are
# linked as well as /consult.
#
# It does not install review hooks, CLIs or logins: llm-jury's cloud installer owns those.
#
# CLOUD_SKILLS_REPO overrides the source (a git URL or a local checkout); CLOUD_SKILLS_REF picks
# the branch (default main).
set -euo pipefail

src="${CLOUD_SKILLS_REPO:-https://github.com/Screddyice/claude-code-harness.git}"
ref="${CLOUD_SKILLS_REF:-main}"
dest="$HOME/.local/share/claude-code-harness"

if [ -d "$dest/.git" ] && git -C "$dest" fetch -q --depth 1 origin "$ref" 2>/dev/null \
    && git -C "$dest" checkout -q --detach FETCH_HEAD 2>/dev/null; then
  :
else
  rm -rf "$dest"
  mkdir -p "$(dirname "$dest")"
  git clone -q --depth 1 --branch "$ref" "$src" "$dest"
fi

targets=("$HOME/.claude/CLAUDE.md")
if [ -n "${CLAUDE_CONFIG_DIR:-}" ] && [ "$CLAUDE_CONFIG_DIR" != "$HOME/.claude" ]; then
  targets+=("$CLAUDE_CONFIG_DIR/CLAUDE.md")
fi
for target in "${targets[@]}"; do
  python3 "$dest/scripts/managed-block.py" "$target" claude-code-harness \
    "$dest/examples/CLAUDE.md.global.example"
done

bash "$dest/scripts/cloud-components.sh" claude "$@"
echo "cloud-bootstrap: Claude harness $(git -C "$dest" rev-parse --short HEAD) installed"
