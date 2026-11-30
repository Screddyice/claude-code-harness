---
name: model-routing
description: >-
  Shawn's machine-level model routing. Use whenever you delegate work to another model or agent:
  spawning a subagent, starting a headless Claude, Codex, Cursor or Devin run, launching a Cursor or
  Claude cloud agent, or starting a Screddy IDE thread. One JEV judgment classifies the sub-task,
  rates its difficulty and picks a best-first ladder of models; Devin is the top tier for hard,
  long-horizon engineering. Out-of-credits or quota failures fall through to the next model, so the
  task still runs. The main session keeps its own model.
---

# Model routing

The main conversation stays on the model the user chose for it. Each **delegated** sub-task gets a
model picked for that task, for best quality, by one quick JEV decision (fractions of a cent) that
answers three things: the task class, how hard it is (0-4), and whether it needs long-horizon
autonomous work. The policy is `routing.json` next to this file; every rung there says *why*.

## The ladder: what runs, in what order, and why

Each route is a ladder, best first. `run` walks it at runtime until a rung serves the task.

1. **Devin (top tier, only when it is needed).** Used when JEV rates the task hard (difficulty ≥ 3)
   *and* long-horizon (≥ 0.80 that it needs many files or systems and repeated build-test-fix
   cycles), for implementation, deep reasoning or long-context work. Also when you pass
   `--escalate` because cheaper tiers failed on a hard task. Never for quick edits, reviews, writing
   or visual work, and never from the keyword fallback.
   - Devin Cloud (`devin --cloud`): an autonomous engineer with its own machine.
   - Devin SWE-2.1 Max locally: the strongest Devin model, when Cloud can't run.
2. **The host's own models for the class**, strongest first (table below), with the strength set
   per rung: Codex effort `medium`/`high`/`xhigh`, Cursor model variants `-high`/`-xhigh`.
3. **The same class on the other providers** (Claude → Codex → Cursor), so one provider running out
   doesn't stop the task.
4. **Always available:** Grok 4.7 High in the personal Cursor plan, then Devin's free SWE-2 Flash
   Medium. Every ladder ends here.

| Class | Claude Code | Codex | Cursor (personal) | Screddy IDE |
|---|---|---|---|---|
| quick_edit | Sonnet 5.5 → Opus 5.5 | gpt-6.2-sol medium → astra medium | composer-2.5 → grok-4.7-low | grok-4.7 → Sonnet 5.5 |
| implementation | Opus 5.5 → Fable 5.2 → Sonnet 5.5 | gpt-6.2-astra high → sol high | gpt-5.3-codex-high → opus-5-5-high → grok-4.7-high | codex astra → Opus 5.5 |
| deep_reasoning | Fable 5.2 → Opus 5.5 | astra xhigh → sol xhigh | fable-5-2-xhigh → opus-5-5-high → grok-4.7-xhigh | Fable 5.2 → Opus 5.5 |
| long_context | Opus 5.5 → Fable 5.2 | astra high → sol high | gpt-5.6-sol-high → grok-4.7-high | Opus 5.5 → codex astra |
| review | Opus 5.5 → Fable 5.2 | astra high → sol high | opus-5-5-high → gpt-5.6-sol-xhigh → grok-4.7-xhigh (no Claude when the author is Claude) | Opus 5.5 → codex astra (codex → grok when the author is Claude) |
| writing | Fable 5.2 → Opus 5.5 | astra medium → sol medium | fable-5-2-high → opus-5-5-high → grok-4.7-high | Fable 5.2 → Opus 5.5 |
| visual | Opus 5.5 → Sonnet 5.5 | gpt-6.1-terra high → astra high | opus-5-5-high → gemini-4-argon-high → grok-4.7-high | codex terra → Opus 5.5 |

Why these: Fable 5.2 is the strongest reasoner and writer; Opus 5.5 is the steadiest coder and
reviewer with 1M context; Sonnet is fast and precise for small edits; gpt-6.2-astra is OpenAI's most
capable coder (effort scales with difficulty); gpt-6.1-terra is built for visual and computer-use
work; Cursor's composer is made for quick in-editor edits; Grok is included in the plan, so it is
the safety net. `route-model ladder --host <host> --class <class>` prints any ladder with the why
and marks rungs that are unavailable right now.

If JEV is unsure about the class (confidence under 0.80, or the top two within 0.20), the router
takes `deep_reasoning`, since the goal is quality. If JEV can't be reached, a keyword fallback
routes, never escalates to Devin, and the log says `decided_by: fallback`.

## Out of credits never fails the task

`route-model run` checks every attempt on every provider (Devin, Claude, Codex, Cursor, Screddy) for
out-of-credits, quota, usage-limit ("not included in your weekly usage", "hit your usage limit",
"Upgrade to Pro"), rate-limit (429, overloaded), auth (not logged in, 401, invalid key) and
model-access errors, including Claude and Cursor turns that exit 0 but report an error. On a hit it
marks that model unavailable (24 h for credits, quota, auth and model access; 15 min for rate
limits), logs a `fallback` line, prints `retrying on <next>` to stderr and re-runs the same task on
the next rung. Any other failure (crash, timeout) also moves to the next rung without marking the
model. The run fails, exit 1 with `exhausted: true`, only when every rung failed. `route` and the
Claude hook skip models marked unavailable.

`route-model probe --host <host>` sends a one-line prompt to every model a host can use and records
which ones serve now (useful after a plan change).

## How to use it

The router is `scripts/route_model.py` in this skill's folder (on the Mac also `~/.local/bin/route-model`;
the installer links `~/.local/bin/devin` to the Devin CLI Screddy's IDE installed).

- **Claude Code:** automatic. A PreToolUse hook gives every Agent/Task call the best live Claude
  model (`sonnet`, `opus` or `fable`) unless the call names one. The Agent tool only takes Claude
  models, so for Devin-tier work run `route-model run --host claude` instead.
- **Best everywhere else, one step:** `route-model run --host <claude|codex|cursor|screddy|devin> --task "<brief>" --cwd <dir>`.
  It routes, runs, falls back as needed, and logs the model that actually served. Add
  `--read-only` for review or investigation that must not edit files, `--escalate` to put Devin on
  top, `--author <model>` when reviewing another model's work.
- **Route only:** `route-model route --host <host> --task "<brief>"` and use the `via`, `model`,
  `effort` (Codex) or `provider` (Screddy) it prints. If that model then fails for credits or quota,
  move to the next entry in its `ladder`.
  - Cursor CLI: `cursor-agent-personal -p --model <model>` (personal account only).
  - Codex: `codex exec -m <model> -c model_reasoning_effort=<effort> ...`.
  - Devin: `devin --cloud -p ...` or `devin -p --model <model> ...`.
  - Screddy IDE: `~/.screddys-ide/bin/t3 thread start --provider <provider> --model <model> ...`.

Don't route the main session, small judgments (use JEV directly) or work you are doing yourself.
Keep secrets, screenshots, client-confidential and RS21 content out of the task text; JEV sees it,
and Devin Cloud runs it on Devin's machines.

## Log

Every decision is appended to `~/.local/state/model-routing/routing.jsonl` (mode 0600): time, host,
class, difficulty, long-horizon score, whether it escalated, the ladder, the model, JEV confidence,
receipt and cost; for `run`, each attempt, each fallback (from, to, kind), the models that served
and whether they match. Task text is never logged, only a hash and its length. Model availability
is cached in `~/.local/state/model-routing/availability.json`.
