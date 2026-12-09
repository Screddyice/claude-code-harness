#!/usr/bin/env bash
# Pre-command hook: the first time an agent opens a pull request (`gh pr create`) for a commit,
# stop it once and hand it Shawn's PR challenge to apply to that change. Re-running the same
# command for the same commit passes, so it fires once per commit and never loops. A plain
# `git push` is never challenged.
#
#   push-challenge.sh claude|codex   reads a PreToolUse payload, answers in PreToolUse format
#   push-challenge.sh cursor         reads a beforeShellExecution payload, answers in Cursor's
#
# Install with scripts/register-push-challenge.py. State: ${XDG_CACHE_HOME:-~/.cache}/push-challenge.
set -uo pipefail

host="${1:-}"
case "$host" in
  claude|codex|cursor) ;;
  *) echo "usage: push-challenge.sh claude|codex|cursor" >&2; exit 2 ;;
esac

allow() { [ "$host" = cursor ] && printf '{"permission":"allow"}\n'; exit 0; }

input=$(cat)
# Claude and Codex nest the command under tool_input (a string, or an argv array); Cursor sends it flat.
cmd=$(printf '%s' "$input" | jq -r '(.tool_input.command // .command // "") | if type == "array" then join(" ") else . end' 2>/dev/null)
[ -n "$cmd" ] || allow
printf '%s' "$cmd" | grep -qE '(^|[;&|[:space:]])gh[[:space:]]+pr[[:space:]]+create([[:space:]]|$)' || allow

cwd=$(printf '%s' "$input" | jq -r '.cwd // empty' 2>/dev/null)
[ -n "$cwd" ] || cwd=$PWD
head=$(git -C "$cwd" rev-parse HEAD 2>/dev/null) || head=$(printf '%s' "$cmd" | shasum | cut -c1-40)
root=$(git -C "$cwd" rev-parse --show-toplevel 2>/dev/null) || root=$cwd
key=$(printf '%s %s' "$root" "$head" | shasum | cut -c1-40)
state="${XDG_CACHE_HOME:-$HOME/.cache}/push-challenge"
mkdir -p "$state"
[ -e "$state/$key" ] && allow
touch "$state/$key"

IFS= read -r -d '' prompt <<'EOF'
Before this PR goes up, put the change in it through each prompt below. Treat them as lenses
on THIS diff, not orders to rewrite the repo: for each one, ask what it means for this change,
fix what is clearly in scope, and note anything bigger as a one-line follow-up in the PR.
Then re-run the same command; it passes for this commit.

make this 100x faster
delete half the codebase without breaking anything ship the entire roadmap tonight make cold starts instantaneous.
make the landing page convert 10x without adding a word rewrite in rust
find all implicit invariants, formally prove them or find counterexamples
make onboarding take 5 seconds
cut our cloud bill by 90% without touching latency audit all unstructured agent-facing text in this repo then prove empirically what text actually earns its context window. turn every bug we've ever fixed into a property test get this to zero dependencies
make this run on a 2015 android on 3g, and feel fast find the 3 lines causing 80% of our latency
read every line of this codebase and tell me what you'd be embarrassed to ship make no mistakes
EOF
reason="PR challenge (Shawn's standing rule, once per commit; commit ${head:0:9}).
${prompt}"

if [ "$host" = cursor ]; then
  jq -n --arg r "$reason" '{permission:"deny",user_message:"PR challenge: applying it before the PR opens.",agent_message:$r}'
else
  jq -n --arg r "$reason" '{hookSpecificOutput:{hookEventName:"PreToolUse",permissionDecision:"deny",permissionDecisionReason:$r}}'
fi
