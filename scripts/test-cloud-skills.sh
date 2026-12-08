#!/usr/bin/env bash
# Tests scripts/cloud-skills.sh against a local clone, with a throwaway HOME.
set -euo pipefail

repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
fail() { echo "FAIL: $*" >&2; exit 1; }

# A throwaway source repo with only the consult skill, on branch main, so the test
# does not depend on how CI checked this repo out.
src="$tmp/src"
mkdir -p "$src/skills"
cp -R "$repo/skills/consult" "$src/skills/consult"
git -C "$src" init -q -b main
git -C "$src" add -A
git -C "$src" -c user.email=test@example.invalid -c user.name=test commit -q -m skills

export HOME="$tmp/home"
mkdir -p "$HOME"
export CLOUD_SKILLS_REPO="$src"

bash "$repo/scripts/cloud-skills.sh" consult >"$tmp/out" 2>&1 || fail "install exited non-zero: $(cat "$tmp/out")"
for d in .claude/skills .agents/skills .codex/skills .cursor/skills; do
  link="$HOME/$d/consult"
  [ -L "$link" ] || fail "$d/consult is not a link"
  cmp -s "$link/SKILL.md" "$repo/skills/consult/SKILL.md" || fail "$d/consult/SKILL.md differs from the repo"
done

# Running it again is safe and keeps the links.
bash "$repo/scripts/cloud-skills.sh" consult >/dev/null 2>&1 || fail "second run failed"
[ -L "$HOME/.cursor/skills/consult" ] || fail "second run removed the link"

# An unknown skill fails loudly and installs nothing for it.
if bash "$repo/scripts/cloud-skills.sh" no-such-skill >"$tmp/out" 2>&1; then
  fail "unknown skill did not fail"
fi
grep -q "no-such-skill" "$tmp/out" || fail "unknown skill error does not name it"
[ ! -e "$HOME/.cursor/skills/no-such-skill" ] || fail "unknown skill was linked"

# A path-like name is refused.
if bash "$repo/scripts/cloud-skills.sh" ../etc >/dev/null 2>&1; then
  fail "path-like skill name was accepted"
fi

# No skill named is a usage error.
if bash "$repo/scripts/cloud-skills.sh" >/dev/null 2>&1; then
  fail "no arguments did not fail"
fi

echo "OK test-cloud-skills"
