---
name: mission-control
description: >-
  Use when Shawn mentions Mission Control (Screddy's IDE on his Mac), e.g. "send
  this to Mission Control", "what's running in Mission Control", or asks to
  start, message, check on, or list Screddy's IDE threads.
---
# Mission Control (Screddy's IDE)

Shawn calls Screddy's IDE "Mission Control": it's where real work gets done. Use this for asks like "send this to Mission Control", "ask Mission Control to…", "what's running in Mission Control", or "check on the Mission Control thread".

Screddy's IDE runs a local T3 Code server on Shawn's Mac. Drive it with its bundled CLI through machine-targeted Shell. Same CLI the iMessage bridge uses, but this path never touches iMessage.

## Preflight (one Shell call)

- Machine: Screddys MacBook Pro, machineId `e2385f1f-7500-4e66-b780-17e147cc1807` (user `screddy`). Every call raises an approval card, so batch steps into one command.
- The Mac's shell is **zsh**: unquoted `$var` does NOT word-split. Write subcommands literally (`$T thread show ...`), never `$T $sub` where sub="thread show".
- Binary: `~/.screddys-ide/bin/t3` (shell launcher for the app's bundled CLI). Data dir: `~/.screddys-ide`.
- Health: `curl -s -m 5 -o /dev/null -w '%{http_code}\n' http://127.0.0.1:3773/` must print `200`.
- Always pass `--json --base-dir ~/.screddys-ide --log-level error`. Without `--log-level error` logs can land on stdout before the JSON. The result is always the **last line** of stdout: parse `tail -1`.

```sh
T=~/.screddys-ide/bin/t3; B=~/.screddys-ide
curl -s -m 5 -o /dev/null -w '%{http_code}\n' http://127.0.0.1:3773/
```

## Recipes (verified)

Pass the message on stdin with `-` so quotes and newlines are safe.

**Start a thread** (default project `~/projects/_workspace` unless Shawn names one; omit `--model` so the project's default model is used):
```sh
printf '%s' "$MSG" | $T thread start ~/projects/_workspace - --title "Grok CTO" --json --base-dir $B --log-level error
# -> {"threadId":"mcp:…","projectId":"…","runId":"run:thread:…:ordinal:1"}
```
Other flags: `--model <slug>` (with `--provider <id>`), `--worktree <ref>` + `--branch <name>` for a new git worktree. `<project>` is a project id or any path inside the project.

**Send to an existing thread** (a busy thread gets it as its next turn; nothing is interrupted):
```sh
printf '%s' "$MSG" | $T thread send "$ID" - --json --base-dir $B --log-level error
# -> {"threadId","link","messageId","runId","status":"starting","delivery":"started"}
```

**Show a thread** (state + latest N messages):
```sh
$T thread show "$ID" --messages 3 --json --base-dir $B --log-level error
# -> {"thread":{threadId,title,status,pendingRequestCount,activeRunId,latestRunId,model,projectId,link,…},
#     "messages":[{"role":"user"|"assistant","runId","text"}]}
```
Drop `--json` for a readable text view.

**List threads** (newest first):
```sh
$T thread list --project ~/projects/_workspace --json --base-dir $B --log-level error
$T thread list --all-projects --json --base-dir $B --log-level error
# -> [{threadId,title,status,model,projectId,latestRunId,settled,updatedAt,…}]
```

## Threads

- Use a dedicated **"Grok CTO"** thread for general talk, or a per-task thread with a clear title (e.g. "Grok: fix X").
- Reuse before creating: `thread list`, match on `title`, take its `threadId`, then `thread send`.
- **Never** use or post in the **"Texting assistant"** thread (that is the phone's iMessage chat).

## Run, poll, report (no `--wait`)

Do not use `--wait`; it blocks the Shell call. Start or send, then poll `thread show` every 10–20 s in one shell loop capped at ~3 min. If still running, end the turn and poll again later.

Status from `thread.status` and `thread.pendingRequestCount`:
- `starting` / `running` (with `activeRunId` set): still working.
- `completed`: finished. The reply is the last `messages[]` item with `role: "assistant"` and the `runId` you started.
- `failed` / any other stop: report it with the last assistant text.
- **Waiting for an answer**: `pendingRequestCount > 0` (status `waiting`; with `--wait` the CLI exits 2). Tell Shawn what it's asking and, with his answer, reply via `thread send "$ID" -`.
- `idle`: an existing thread with no run in progress.

Poll loop example:
```sh
for i in $(seq 1 12); do
  S=$($T thread show "$ID" --messages 1 --json --base-dir $B --log-level error 2>/dev/null | tail -1 |
    python3 -c "import sys,json;t=json.load(sys.stdin)['thread'];print(t['status'],t['pendingRequestCount'])")
  echo "$S"; case "$S" in running*|starting*) sleep 15;; *) break;; esac
done
```

## Guardrails

- Ask Shawn first before any delete, force-push, spending money, or messaging anyone — including tasks you hand to the IDE agent that would do those.
- Never touch RS21 repos or org work.
- Never print tokens, passwords, or env values; filter with `grep -iv token` and redact if one appears. Don't read `~/.screddys-ide/imessage-bridge.json` values.
- Never send through BlueBubbles, never run or edit the iMessage bridge (`integrations/imessage-bridge/`).

## Troubleshooting

- Health check isn't `200`: Screddy isn't running. Ask Shawn to open the Screddy app; don't start a server yourself.
- `T3 Code has moved or been removed` (exit 127): `/Applications/Screddy.app` is missing; Shawn should open the app once to rewrite the launcher.
- Help prints the generic "Run T3 Code in this terminal…" page: the subcommand wasn't parsed (usually the zsh quoting issue above). `$T thread start -h` shows the real help.
- `json.decoder.JSONDecodeError` / non-JSON output: you forgot `--log-level error`, or parsed the whole stdout instead of `tail -1`, or the command errored (check stderr).
- `Unrecognized flag: --base-dir` / `Unknown subcommand`: the command doesn't exist. There is no `t3 project list`; `t3 project` only has add/remove/rename. Find project ids via `thread list --all-projects`.
- Wrong data or empty lists: check `--base-dir ~/.screddys-ide`.
