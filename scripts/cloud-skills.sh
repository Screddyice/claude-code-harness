#!/usr/bin/env bash
# Install skills from this repo into a fresh cloud machine (Cursor cloud agent, Codex cloud,
# Claude Code cloud). Paste one line into the environment's install or setup step:
#
#   curl -fsSL https://raw.githubusercontent.com/Screddyice/claude-code-harness/main/scripts/cloud-skills.sh | bash -s consult
#
# It clones this public repo into ~/.local/share/claude-code-harness (or updates that clone)
# and links each named skill into the folders Claude, Codex and Cursor read:
# ~/.claude/skills, ~/.agents/skills, ~/.codex/skills and ~/.cursor/skills.
# Safe to run again. An unknown skill name fails and links nothing for it.
#
# CLOUD_SKILLS_REPO overrides the source (a git URL or a local checkout); CLOUD_SKILLS_REF picks
# the branch (default main).
set -euo pipefail

if [ "$#" -eq 0 ]; then
  echo "usage: cloud-skills.sh <skill> [<skill> ...]" >&2
  exit 2
fi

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

status=0
for name in "$@"; do
  case "$name" in
    *[!a-z0-9-]*|"") echo "cloud-skills: refusing skill name '$name'" >&2; status=1; continue ;;
  esac
  skill="$dest/skills/$name"
  if [ ! -f "$skill/SKILL.md" ]; then
    echo "cloud-skills: no skill '$name' in $src@$ref" >&2
    status=1
    continue
  fi
  for d in "$HOME/.claude/skills" "$HOME/.agents/skills" "$HOME/.codex/skills" "$HOME/.cursor/skills"; do
    mkdir -p "$d"
    ln -sfn "$skill" "$d/$name"
  done
  echo "cloud-skills: installed $name for Claude, Codex and Cursor ($(git -C "$dest" rev-parse --short HEAD))"
done
exit "$status"
