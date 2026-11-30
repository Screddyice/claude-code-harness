---
name: shawn-project-provisioning
description: >-
  Use for Shawn's requests to provision project folders, dotenv files, or scoped
  app access on his Mac or in Claude Cloud, Cursor Cloud, and Grok Bot.
---
# Shawn's project provisioning

Use the personal Shawn Reddy Grok Bot account and verify the selected bot, connected device, repository owner, and target environment before making changes. For local work, use the available direct device tools on the registered `Screddys MacBook Pro`. Screddy verified read-only file metadata through that connection. Use native screen controls for UI tasks on the computer they actually reach. In the verified setup, Grok Bot's screen controls reach its hosted computer, whose filesystem is separate from the Mac. Confirm the actual device and canonical path before opening folders. Prefer a supported connector or CLI for an already authorized service action once the target is established.

## Local paths and dotenv

The Mac's project root is `/Users/screddy/projects` (`~/projects`). Route Team Nebula (`teamnebula-ai`) to `~/projects/TMN`, Shawn's personal `Screddyice` projects to `~/projects/SRC`, and `Reddy2help` projects to `~/projects/R2H`. Use established `~/TeamNebula` checkouts in place. Keep new checkouts and builds local, with temporary work under `~/projects/_workspace`. Keep customer and RS21 scope separate.

The shared inventory lives at `~/projects/.env`. The three scoped files are `~/projects/TMN/.env`, `~/projects/SRC/.env`, and `~/projects/R2H/.env`. Read the applicable `AGENTS.md`, repository root, and Git origin first. TMN uses `TMN_`, SRC uses `SRC_` and `SCREDDY_`, and R2H uses `REDDY2HELP_`. Compare aliases only when necessary and never assume equal names or prefixes mean equal credentials. Where the local project documents it, load individually selected keys with `claude-project-env --shared KEY -- command` from the verified checkout. Keep local dotenv files private (`0600`) and report only paths, key names, and presence or counts. Keep credential values in the approved scoped secret store and out of chat, memory, skills, screenshots, logs, and Git.

## Cloud routes

In Claude Cloud, select the matching `TMN`, `SRC`, or `R2H` preset with `/root/projects` and `/root/projects/<ORG>`. Use existing preset Network Secrets for protected API calls and `cloud-ssh` for the matching organization's non-admin host. In Shawn's personal Cursor Cloud, verify the repository environment before using its scoped Runtime Secrets and `$HOME/projects/<ORG>`. The verified examples are `teamnebula-ai/hyperscale` for TMN, `Screddyice/src-os` for SRC, and `Reddy2help/r2h-os` for R2H. Cursor's scoped helpers are `~/.local/bin/cursor-cloud-ssh` and `~/.local/bin/cursor-neon-readonly-check`. A grant for one provider or repository applies only there.

For database checks, use the exact configured target: HyperCrawl staging for TMN, `srcos` for SRC, and R2HOS `nebos_v2` for R2H. Verify an authenticated `SELECT 1` with read-only transaction mode. TMN also has the HyperScale Cloud SQL check and native `tmn_hyperscale_read` campaign and saved-prospect tools scoped to Team Nebula. For SSH, match the non-admin login to its own host on port 22. Keep production, personal, and cross-tenant credentials under their existing owners. For an unresolved key, identify the exact service, owner, permission, repository, and environment before binding it. Use today's request to determine authorized changes.

After provisioning, check the saved target and run a fresh session through the intended entry point. Verify actual authenticated behavior, preserve existing authorized settings, and report any named gaps. For a local inventory test, use your own computer-use connection to check folder/file metadata only. If that device is unavailable, report which host you reached and which check remains open.
