# Skills sync

`scripts/skills-sync.py` keeps the shared agent skills the same on every host Shawn uses. It runs weekly
on the Mac from launchd (`com.screddy.skills-sync`, Mondays 9:15 AM Pacific, outside the 11 PM–7 AM quiet
hours) and texts one plain summary through the iMessage bridge's loopback `/notify` route.

## Source of truth

Git, never a host folder. `config/skills-sync.json` lists the checkouts:

| Source | Skills |
| --- | --- |
| `teamnebula-ai/tmn-skills` (`skills/`) | every `tmn-*` team skill |
| `Screddyice/claude-code-harness` (`skills/`) | model-routing, protect-email, and the portable tool skills (gitleaks, trivy, axe-core, madr, uswds, spec-kit, playwright-mcp, chrome-devtools-mcp, tmn-jev-routing) |
| `Screddyice/claude-code-harness` (`skills/grok-box/`) | Grok Bot–only skills and the box's variant of model-routing, used only for the Grok box |
| `Screddyice/smart-agents` (`plugin/skills/`) | operational-lessons |

Names containing `rs21` are excluded everywhere. To share a new skill, add its folder to one of these
repos through a PR. A skill that exists only on one host is left alone and is not reported as drift.

## What each run does

1. Fetches each source and fast-forwards it only when it is clean and on `main`. It never pushes,
   resets or switches branches; a dirty or diverged checkout is reported instead.
2. Scans every source skill for tokens, private keys, phone numbers and the personal terms in
   `~/.config/skills-sync/private-terms.txt` (local only, never committed). A match holds the skill back
   from every host and is reported.
3. Local hosts, fixed automatically:

   | Host | Folders it reads | Installs into |
   | --- | --- | --- |
   | Claude Code | `~/.claude/skills` (+ the smart-agents plugin) | `~/.claude/skills` |
   | Cursor | `~/.cursor/skills`, `~/.claude/skills` | `~/.cursor/skills` |
   | Codex | `~/.codex/skills`, `~/.agents/skills` | `~/.agents/skills` |

   Missing skills are linked to the source checkout, so the next `git pull` updates them. A stale real
   folder is moved to `~/.local/state/skills-sync/backups/<run>/` before it is replaced. Links left by a
   skill the source deleted are removed. `model-routing` is pinned by `scripts/install-model-routing.py`,
   so it is only reported.
4. Plugins: the installed `smart-agents@smart-agents` version is compared with the repo's
   `.claude-plugin/plugin.json`.
5. Hosts with no install API are reported with the exact step:
   - **claude.ai**: zips of changed skills go to `~/.local/state/skills-sync/uploads/claude-ai/`. Upload
     them in Settings > Capabilities > Skills (or Organization settings > Plugins & skills as Owner), then
     run `skills-sync.py mark-uploaded claude-ai`. Anthropic's `/v1/skills` API is workspace-scoped and does
     not reach claude.ai.
   - **ChatGPT**: same zips under `uploads/chatgpt/`; Plugins > Skills > Add > Upload from your computer
     (Business, Enterprise and Edu plans), then `skills-sync.py mark-uploaded chatgpt`.
   - **Grok box**: the Mac cannot write the box. Build a bundle with
     `skills-sync.py bundle skills.tgz --host grok-box` and unpack it on the box. The Grok Bot library
     (`/home/box/agent-data/workflows`) keeps a short `SKILL.md` stub for each `tmn-*` skill that points
     at the full folder in the synced user-skill store (`/cursor/stores/user/skills`). Check both:
     `skills-sync.py verify-dir /cursor/stores/user/skills --host grok-box --manifest manifest.json`, then
     `skills-sync.py verify-dir /home/box/agent-data/workflows --host grok-box --manifest manifest.json`
     for skills missing from the library (stale stubs there are expected). Copy stale folders into the
     store after backing them up, and add missing library skills with the bot's own skill tool.
     `model-routing` and `tmn-x` are box variants.
   - **Claude cloud and Cursor cloud**: sessions start fresh. model-routing ships in the environment setup
     script from `scripts/build-model-routing-cloud-setup.py`; rebuild and paste it when that skill changes.
     Other skills from this repo install with one line in the environment's install or setup step
     (Cursor cloud, Codex cloud, Claude cloud):
     `curl -fsSL https://raw.githubusercontent.com/Screddyice/claude-code-harness/main/scripts/cloud-bootstrap.sh | bash`
    (global instructions plus `/consult`; `cloud-skills.sh` links skills only).
     It pulls `main` on every boot, so a merged change needs no re-paste.

## Commands

```sh
python3 scripts/skills-sync.py check          # report only
python3 scripts/skills-sync.py apply --notify # fix local hosts and text the summary
python3 scripts/skills-sync.py install-launchd && launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.screddy.skills-sync.plist
```

Each run writes `~/.local/state/skills-sync/last-run.json`; launchd logs go to `sync.log` and `sync.err`
beside it. Exit code 0 means everything is in sync and nothing needs Shawn.
