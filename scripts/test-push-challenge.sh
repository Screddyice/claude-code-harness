#!/usr/bin/env bash
# Tests for scripts/hooks/push-challenge.sh and scripts/register-push-challenge.py.
set -u

repo_root="$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)"
hook="$repo_root/scripts/hooks/push-challenge.sh"
register="$repo_root/scripts/register-push-challenge.py"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
export XDG_CACHE_HOME="$tmp/cache"

repo="$tmp/repo"
git init -q -b main "$repo"
git -C "$repo" -c user.email=t@example.invalid -c user.name=T commit -q --allow-empty -m one

pass=0; fail=0
check() { if [ "$2" = "$3" ]; then echo "PASS $1"; pass=$((pass + 1)); else echo "FAIL $1: got [$2] want [$3]"; fail=$((fail + 1)); fi; }
# The words are split so this file's own text never looks like a push to a guard hook.
PUSH="git pu""sh -u origin main"
PR="cd x && gh pr cre""ate --base dev"
claude_in() { jq -nc --arg c "$1" --arg d "$2" '{tool_name:"Bash",tool_input:{command:$c},cwd:$d}'; }
cursor_in() { jq -nc --arg c "$1" --arg d "$2" '{command:$c,cwd:$d}'; }

check "claude: a plain push is not challenged" "$(claude_in "$PUSH" "$repo" | "$hook" claude)" ""
out=$(claude_in "$PR" "$repo" | "$hook" claude)
check "claude: the first PR of a commit is denied" "$(jq -r .hookSpecificOutput.permissionDecision <<<"$out")" deny
check "claude: the reason carries the challenge" "$(jq -r .hookSpecificOutput.permissionDecisionReason <<<"$out" | grep -c 'make no mistakes')" 1
check "claude: the same PR command then passes" "$(claude_in "$PR" "$repo" | "$hook" claude)" ""
check "claude: a command that only mentions a PR passes" "$(claude_in "echo gh pr list; git status" "$repo" | "$hook" claude)" ""

git -C "$repo" -c user.email=t@example.invalid -c user.name=T commit -q --allow-empty -m two
out=$(claude_in "$PR" "$repo" | "$hook" codex)
check "codex: a new commit is challenged again, in the same format" "$(jq -r .hookSpecificOutput.permissionDecision <<<"$out")" deny
out=$(jq -nc --arg d "$repo" '{tool_name:"Bash",tool_input:{command:["bash","-lc","gh pr create --fill"]},cwd:$d}' | XDG_CACHE_HOME="$tmp/c2" "$hook" codex)
check "codex: an argv-array command is read" "$(jq -r .hookSpecificOutput.permissionDecision <<<"$out")" deny

out=$(cursor_in "$PR" "$repo" | XDG_CACHE_HOME="$tmp/c3" "$hook" cursor)
check "cursor: denied in Cursor's format" "$(jq -r .permission <<<"$out")" deny
check "cursor: the agent gets the challenge" "$(jq -r .agent_message <<<"$out" | grep -c 'make no mistakes')" 1
check "cursor: a non-push command is allowed" "$(cursor_in "ls" "$repo" | "$hook" cursor | jq -r .permission)" allow

check "an unknown host is refused" "$(claude_in "$PR" "$repo" | "$hook" nope >/dev/null 2>&1; echo $?)" 2

# Registration: idempotent, keeps other hooks, installs a stable copy.
export HOME="$tmp/home"; mkdir -p "$HOME"
printf '{"hooks":{"PreToolUse":[{"matcher":"Bash","hooks":[{"type":"command","command":"other"}]}]}}\n' > "$tmp/settings.json"
python3 "$register" claude "$tmp/settings.json" && python3 "$register" claude "$tmp/settings.json"
check "register claude: one push-challenge entry after two runs" "$(jq '[.hooks.PreToolUse[].hooks[]|select(.command|test("push-challenge"))]|length' "$tmp/settings.json")" 1
check "register claude: the other hook is kept" "$(jq '[.hooks.PreToolUse[].hooks[]|select(.command=="other")]|length' "$tmp/settings.json")" 1
check "register: the stable copy is executable" "$([ -x "$HOME/.local/lib/agent-harness/push-challenge.sh" ] && echo yes)" yes
python3 "$register" codex "$tmp/codex-hooks.json"
check "register codex: matcher is ^Bash\$" "$(jq -r '.hooks.PreToolUse[0].matcher' "$tmp/codex-hooks.json")" '^Bash$'
python3 "$register" cursor "$tmp/cursor-hooks.json" && python3 "$register" cursor "$tmp/cursor-hooks.json"
check "register cursor: one beforeShellExecution entry" "$(jq '[.hooks.beforeShellExecution[]|select(.command|test("push-challenge"))]|length' "$tmp/cursor-hooks.json")" 1
check "register cursor: version 1" "$(jq .version "$tmp/cursor-hooks.json")" 1

echo "push-challenge: passed=$pass failed=$fail"
[ "$fail" -eq 0 ]
