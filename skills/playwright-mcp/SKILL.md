---
name: playwright-mcp
description: >-
  Use when driving a browser for UI checks or exploratory testing through
  Microsoft Playwright MCP.
---
# Playwright MCP

MCP server for browser automation from [microsoft/playwright-mcp](https://github.com/microsoft/playwright-mcp) (Apache-2.0). npm: `@playwright/mcp`. Latest release: **v0.0.86** (2026-11-18, 10:50 AM PT). Requires Node.js 20+.

This skill is for the MCP server. Microsoft also ships [playwright-cli](https://github.com/microsoft/playwright-cli) as a CLI+skills alternative; use that only if it is already the project's standard.

## Install / verify

Pin the official package. Prefer a connected MCP connector when one exists. Do not install the server globally.

Verify the pinned package (does not start a browser session):

```bash
npx -y @playwright/mcp@0.0.86 --help
```

If Playwright MCP is not already connected, add it through the normal MCP connector flow rather than editing unknown client config files. Suggested stdio config (isolated profile; no attachment to a personal Chrome):

```json
{
  "mcpServers": {
    "playwright": {
      "command": "npx",
      "args": ["-y", "@playwright/mcp@0.0.86", "--isolated", "--headless"]
    }
  }
}
```

`--isolated` keeps the profile in memory and does not write a persistent browser profile to disk. Use headed mode only when a human needs to watch the browser.

## When to use it

- UI checks on local apps, preview deployments, or staging
- Exploratory walks of a page's accessibility tree
- Generating or validating browser steps for a product change

Keep it on test and local app surfaces.

## Safety

- Playwright MCP is **not** a security boundary. It can read and act on anything the browser can.
- Do **not** pass `--extension`, `--cdp-endpoint`, or a `--user-data-dir` that points at a signed-in personal Chrome/Edge profile unless the user explicitly asks to attach to that profile.
- Do **not** pass `--allow-unrestricted-file-access` or `--allowed-hosts *` unless the user explicitly needs that and understands the risk.
- Do not use it to log into the user's personal accounts, to bypass authentication, or to access RS21 or other out-of-scope systems.
- Pull-request actions only on `teamnebula-ai` repositories. Never act on RS21 repositories. Skip archived repositories.
- Never print secrets, session cookies, or credentials you see in the browser or DevTools. Redact them.
