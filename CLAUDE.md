# claude-code-harness

This repository is the Claude Code side of the local agent setup. It carries Claude
hooks, status tooling, and shared utilities.

Codex has a separate source of truth at
[`Screddyice/codex-harness`](https://github.com/Screddyice/codex-harness). Keep Codex
configuration, Codex plugin manifests, and Codex-only installers there. This repo
must not install or register Codex plugins.

`hermes/plugins/cmem/` is the ClaudeMem provider source used by Hermes hosts. The
machine-level ClaudeMem plugin is managed by ClaudeMem itself.

The harness has no Node build. Use the shell and Python checks in `AGENTS.md` and
`README.md`; do not invent an npm build step.

## Outbound email

Before any outbound email job that sends more than 50 emails in total (campaign, sequence, batch, mail merge or loop, counted across all mailboxes and days), and before any automated or cold outreach of any size, load and follow the protect-email skill. If it was skipped, stop sending and run it first.
