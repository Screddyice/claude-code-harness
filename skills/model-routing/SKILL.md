---
name: model-routing
description: >-
  Shawn's machine-level model routing. Use whenever you delegate work to another model or agent:
  spawning a subagent, starting a headless Claude, Codex or Cursor CLI run, launching a Cursor or
  Claude cloud agent, or starting a Screddy IDE thread. One JEV judgment classifies the sub-task
  and picks the best-quality model for it; the choice is logged. The main session keeps its own model.
---

# Model routing

The main conversation stays on the model the user chose for it. Each **delegated** sub-task gets a
model picked for that task, for best quality, by a quick JEV classification (one billed decision,
fractions of a cent). The policy is `routing.json` next to this file; edit it to change a pick.

| Task class | Claude Code | Codex | Cursor (personal account) | Screddy IDE |
|---|---|---|---|---|
| quick_edit | Sonnet 5.5 | gpt-6.2-sol | composer-2.5 | grok / grok-4.7 |
| implementation | Opus 5.5 | gpt-6.2-astra (high) | gpt-5.3-codex-high | codex / gpt-6.2-astra |
| deep_reasoning | Fable 5.2 | gpt-6.2-astra (xhigh) | claude-fable-5-2-xhigh | claudeAgent / claude-fable-5-2 |
| long_context | Opus 5.5 | gpt-6.2-astra | gpt-5.6-sol-high | claudeAgent / claude-opus-5-5 |
| review | Opus 5.5 | gpt-6.2-astra | claude-opus-5-5-high (gpt-5.6-sol-xhigh when the author is Claude) | claudeAgent / claude-opus-5-5 (codex when the author is Claude) |
| writing | Fable 5.2 | gpt-6.2-astra | claude-fable-5-2-high | claudeAgent / claude-fable-5-2 |
| visual | Opus 5.5 | gpt-6.1-terra | claude-opus-5-5-high | codex / gpt-6.1-terra |

If JEV is unsure (confidence under 0.80, or the top two classes within 0.20), the router takes the
`deep_reasoning` model, since the goal is quality. If JEV can't be reached, a keyword fallback
routes and the log says `decided_by: fallback`.

## How to use it

The router is `scripts/route_model.py` in this skill's folder (on the Mac it is also linked as
`~/.local/bin/route-model`).

- **Claude Code:** automatic. A PreToolUse hook gives every Agent/Task call the routed model
  (`sonnet`, `opus` or `fable`) unless the call already names one. Nothing to do.
- **Anywhere else, before you delegate:** run
  `route-model route --host <claude|codex|cursor|screddy> --task "<the sub-task brief>"`
  and use the `model` it prints (and `effort` for Codex, `provider` for Screddy IDE). Pass
  `--author <model>` when the sub-task reviews work another model wrote.
  - Cursor subagent: dispatch it with that model. Cursor CLI: `cursor-agent-personal -p --model <model>`.
    Cursor Cloud Agents: put the model in the launch request. Use the personal account only.
  - Codex: `codex exec -m <model> -c model_reasoning_effort=<effort> ...`.
  - Screddy IDE: `~/.screddys-ide/bin/t3 thread start --provider <provider> --model <model> ...`.
- **To route, run and record the model that actually served in one step:**
  `route-model run --host <host> --task "<brief>" --cwd <dir>`.

Don't route the main session, small judgments (use JEV directly) or work you are doing yourself.
Keep secrets, screenshots, client-confidential and RS21 content out of the task text; JEV sees it.

## Log

Every decision is appended to `~/.local/state/model-routing/routing.jsonl` (mode 0600): time,
host, class, model, how it was decided, JEV confidence, receipt, cost, and for `run` the models
that served and whether they match. Task text is never logged, only a hash and its length.
