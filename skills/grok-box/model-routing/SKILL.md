---
name: model-routing
description: >-
  Use when dispatching a Claude Code, Codex, Cursor CLI or Screddy's IDE run on
  Shawn's Mac for a delegated sub-task, so the model is picked per task.
---
# Model routing for delegated runs on Shawn's Mac

Shawn's Mac has a router at `~/.local/bin/route-model` (skill source: Screddyice/claude-code-harness `skills/model-routing/`). It uses a JEV judgment to classify the task (quick edit, implementation, deep reasoning, long context, review, writing, visual) and picks the best model for the host, skipping models the account can't use.

## Steps
1. Instead of calling the CLI directly, run on the Mac (machine-targeted Shell):
   `route-model run --host <claude|codex|cursor|screddy> --task '<short brief>' --cwd <dir>`
   Or run `route-model route --host <host> --task '<brief>'` and pass the printed model, effort and provider to the CLI yourself.
2. For Cursor, always use `cursor-agent-personal` (Shawn's personal account). Never use the default `cursor-agent`, which is the Team Nebula login.
3. Keep secrets, .env values and RS21 content out of the task text.
4. If a model is refused, the router falls back automatically; `route-model probe --host <host>` shows which models currently work.
5. Picks are logged to `~/.local/state/model-routing/routing.jsonl`; check it when asked which model ran.

The main session keeps its own model; only delegated sub-tasks are routed.
