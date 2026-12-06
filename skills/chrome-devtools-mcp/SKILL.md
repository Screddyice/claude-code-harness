---
name: chrome-devtools-mcp
description: >-
  Use when debugging a web app's UI, performance, or network with Chrome
  DevTools MCP.
---
# Chrome DevTools MCP

Chrome DevTools for coding agents from [ChromeDevTools/chrome-devtools-mcp](https://github.com/ChromeDevTools/chrome-devtools-mcp) (Apache-2.0). npm: `chrome-devtools-mcp`. Latest release: **v1.14.0** (2026-11-24, 6:59 AM PT). Requires Node.js LTS and a current stable Chrome.

Official docs: https://developer.chrome.com/docs/devtools/agents

## Install / verify

Pin the official package. Prefer a connected MCP connector when one exists. Do not install globally.

```bash
npx -y chrome-devtools-mcp@1.14.0 --help
```

**Telemetry and CrUX are on by default.** Always disable both for this environment, and use a temporary isolated profile (not the default `~/.cache/chrome-devtools-mcp/chrome-profile`, which is reused across runs and is not cleaned up).

Suggested stdio config:

```json
{
  "mcpServers": {
    "chrome-devtools": {
      "command": "npx",
      "args": [
        "-y",
        "chrome-devtools-mcp@1.14.0",
        "--isolated",
        "--no-usage-statistics",
        "--no-performance-crux"
      ]
    }
  }
}
```

Equivalent env: `CHROME_DEVTOOLS_MCP_NO_USAGE_STATISTICS=1` (or `CI=1`) disables usage statistics only — still pass `--no-performance-crux` so performance tools do not send trace URLs to the Google CrUX API.

If the server is not already connected, add it through the normal MCP connector flow.

## When to use it

- Debug layout, console errors, network, or performance on a local or staging web app
- Inspect DOM and DevTools data while fixing a frontend bug

Use alongside systematic debugging; this skill is the DevTools attachment, not a replacement for root-cause discipline.

## Safety

- The server exposes the browser's contents to the agent. Do not attach to a signed-in personal Chrome profile (`--user-data-dir` of a real user profile, or a persistent profile that already holds cookies) unless the user explicitly asks.
- Prefer `--isolated`. Do not record or print cookies, `Authorization` headers, or passwords from the network panel.
- Pull-request actions only on `teamnebula-ai` repositories. Never act on RS21 repositories. Skip archived repositories.
- Official support is Google Chrome / Chrome for Testing, not arbitrary Chromium forks.
