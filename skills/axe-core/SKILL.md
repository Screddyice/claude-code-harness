---
name: axe-core
description: >-
  Use when running automated accessibility tests with axe-core or @axe-core/cli
  on a page or UI.
---
# axe-core

Accessibility engine for automated UI testing from [dequelabs/axe-core](https://github.com/dequelabs/axe-core) (MPL-2.0). Latest release: **v4.14.1** (2026-11-16, 3:52 AM PT). npm: `axe-core@4.14.1`.

MPL-2.0 is file-level copyleft if you modify axe-core itself. Using it as a scanner or test dependency is the usual path; do not vend a modified engine into a client deliverable without a license review.

Automated axe runs catch a substantial share of WCAG issues and will also return incomplete results that need manual review. This skill is the engine and CLI; feed findings into the project's accessibility playbook rather than replacing it.

## Install / verify

Do not install global packages. Pin official npm packages.

In a project (unit / integration tests):

```bash
npm install --save-dev axe-core@4.14.1
# or: pnpm add --save-dev axe-core@4.14.1
```

Page-level CLI (same major.minor as the engine; package `@axe-core/cli@4.14.1`, MPL-2.0, from [dequelabs/axe-core-npm](https://github.com/dequelabs/axe-core-npm)):

```bash
npx -y @axe-core/cli@4.14.1 --help
```

The CLI drives a real browser (Chrome / Chromedriver). Use `npx`; do not `npm install -g`.

## Recipes

CLI against a URL (save JSON; keep human summary in the review):

```bash
npx -y @axe-core/cli@4.14.1 --stdout --tags wcag2a,wcag2aa,wcag21aa,wcag22aa \
  "$URL" > /tmp/axe-results.json
```

In tests, run `axe.run()` (or the project's `@axe-core/playwright` / Cypress helper if already present) when new UI is visible. Fail the test on `violations`; treat `incomplete` as manual follow-up, not a silent pass.

```js
const axe = require("axe-core");
const results = await axe.run();
// results.violations — must fix or formally defer
// results.incomplete — needs a human check
```

## Reporting

For each violation: rule ID, impact, WCAG tags, selector, and a short failure summary. Do not dump full HTML snapshots into tickets when they may contain personal data. Incomplete checks stay on the manual list.

## Safety

- Pull-request actions only on `teamnebula-ai` repositories. Never act on RS21 repositories. Skip archived repositories.
- Never print secrets or personal data found in page content. Redact them.
- Only scan URLs or apps you are authorized to test (local, staging, or the client's agreed surface).
