---
name: consult
description: >-
  Ask another AI model for a read-only second opinion through llm-jury's
  consult_peer MCP tool. Use for /consult, "peer consult", "second opinion",
  "ask another model"; before a material design or code decision; when the same
  check has failed twice; or before reporting a non-trivial change done.
---

# consult — peer second opinion

> **Clarify first.** If the user typed `/consult` without a question, ask what the peer
> should check. If a hook already returned a review this turn, do not ask again.

**North star:** one call to the `consult_peer` tool. The answer is advisory. If the tool is
missing or errors, say so and continue.

**Who answers.** You cannot pick the peer. The tool asks the first available model in the
calling host's llm-jury chain and never the host's own model. By default, a Claude session
gets Codex, then Grok, Cursor, Devin; a Cursor or Codex session gets Claude first, then the
others. The chain can be changed in `~/.config/llmjury/peer-review.json` (`chains`). If the
user asks for one specific model, for example "ask Claude" from a Claude session, say this
tool cannot reach it and offer the consult from the chain instead. The JSON reply names the
peer that answered: report it.

This skill only tells the agent when and how to call the tool. It does not install CLIs,
seed logins or register hooks. The automatic first-edit and end-of-turn reviews are
llm-jury's hooks, and JEV picks the reviewer inside them. Adding another hook here would
review the same edit twice.

## When to call `consult_peer`

Call it yourself only when no peer has reviewed this turn yet:

| Moment | Send |
|---|---|
| Before an edit that touches migrations, data, auth, infra, deploy, CI or shared config, or that picks one of two valid designs | The decision, the options, and the files or config it touches. Send enough for any peer to judge it, since you do not choose which one answers. |
| The same check, test or build has failed twice, or an error is still unexplained after one look | The failing output. |
| You are about to report a non-trivial change done | The final diff, once. |

Skip docs, comments, formatting and wording. Skip an answer under 200 characters. Never put
secrets in the question or the context.

## How to call it

MCP server `peer-consult`, tool `consult_peer`:

- `repo_path`: absolute path of the folder you are working in (required)
- `question`: at most 2,000 characters (required)
- `context`: at most 16,000 characters

Read the JSON. Check every finding against the code and tests before it changes the work. A
peer does not get a vote. If the call fails, say the peer was unavailable and finish with
your own checks.

## Where the server comes from

- **Mac:** llm-jury's `deploy/peer-hooks/install.py` registers `peer-consult` for Claude,
  Codex and Cursor as `python ~/.local/lib/llmjury/peer_consult_mcp.py serve <claude|codex|cursor>`,
  using the Python of its `llm-jury-verify` install. If the tool is missing, rerun that
  installer ("Claude Code and Cursor peer hooks" in the llm-jury README).
- **Cursor cloud agent:** a dashboard stdio server, no arguments, whose command is the path
  llm-jury's cloud `install.sh` reports: `/usr/local/bin/llmjury-consult-peer` when that
  folder is writable. Otherwise run `echo "$HOME/.local/bin/llmjury-consult-peer"` on the
  agent and paste the full path it prints. Never paste a path that starts with `~`: the
  dashboard starts the server without a shell. Check the path with `ls -l` first.

Cloud setup is `deploy/cursor-cloud/README.md` in llm-jury. Until it reaches `main`, read it
in [llm-jury#94](https://github.com/Screddyice/llm-jury/pull/94/files) (Claude and Codex
logins) and [llm-jury#95](https://github.com/Screddyice/llm-jury/pull/95/files) (JEV, step 7).
In short, a cloud agent needs:

- `CLAUDE_CODE_OAUTH_TOKEN` from `claude setup-token`. Do not set `ANTHROPIC_API_KEY` or
  `ANTHROPIC_AUTH_TOKEN`.
- `CODEX_AUTH_JSON`, the contents of `~/.codex/auth.json`. One cloud agent at a time.
- Optional JEV: the secret `JEV_OPENROUTER_API_KEY` and the variables `JEV_OPENROUTER_OWNER`
  (checked at boot), optional `JEV_OPENROUTER_WORKSPACE`, and `JEV_ACCOUNT`. Each Cursor
  account uses its own key. A key whose owner does not match is refused, and the hook keeps
  its fixed reviewer order.

## Checklist

- [ ] The question is specific and the context has no credentials
- [ ] `consult_peer` was called once, or a hook had already reviewed this turn
- [ ] Findings were checked against the code before they changed the work
- [ ] A missing tool or login was reported, and the task continued

## Anti-patterns

- Registering another `postToolUse` or `stop` hook for the same peer review
- Calling `claude` or `codex` yourself, or calling `jev_decide` to decide the consult
- Treating a peer verdict as permission to skip tests
- Vendoring llm-jury into a target repo
