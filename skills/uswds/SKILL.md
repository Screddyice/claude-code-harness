---
name: uswds
description: >-
  Use when building or restyling a US government-facing site with the U.S. Web
  Design System (USWDS).
---
# U.S. Web Design System (USWDS)

Design system from [uswds/uswds](https://github.com/uswds/uswds) for fast, accessible, mobile-friendly government sites. Latest release: **v3.14.0** (2026-08-18, 1:08 PM PT). npm: `@uswds/uswds@3.14.0`. Docs: https://designsystem.digital.gov

## License

The GitHub API reports the repo license as "Other". Read [LICENSE.md](https://github.com/uswds/uswds/blob/v3.14.0/LICENSE.md) before vendoring fonts or icons.

- GSA modifications are waived worldwide under **CC0 1.0**.
- Source Sans Pro, Merriweather, and Public Sans remain under the **SIL Open Font License 1.1** (reserved font names apply).
- Roboto Mono and Google Material Icons remain under **Apache-2.0**.
- `dist/img/sprite.svg` is a joint work (Apache-2.0 icons plus GSA CC0 modifications).

Keep license notices when you copy fonts, icons, or the sprite into a project.

## Install (in the project, not globally)

```bash
npm install --save @uswds/uswds@3.14.0
# Verify
node -p "require('@uswds/uswds/package.json').version"   # expect 3.14.0
```

Compiled assets live in `node_modules/@uswds/uswds/dist/` (`css/`, `js/`, `fonts/`, `img/`). Source Sass lives under `packages/`. Most projects should compile Sass with their own theme settings rather than shipping the precompiled `uswds.min.css` long term. Developer start: https://designsystem.digital.gov/documentation/getting-started-for-developers/

If you only need a short prototype, you may reference `dist/css/uswds.min.css` and `dist/js/uswds.min.js` plus the fonts and images from `dist/`.

## Usage

- Use USWDS components, tokens, and utility classes instead of a one-off visual system when the surface must look and behave like a government site.
- Follow USWDS accessibility guidance and pair it with automated axe checks plus the project's accessibility playbook.
- Do not restyle official USWDS components in ways that break their accessible names, focus, or keyboard behavior.
- Prefer official component markup from the current v3 documentation over copied HTML from an old site.

## Safety and language

- Do not claim federal contracts or imply a government endorsement. Use sector language, not client names, unless you have sign-off.
- Pull-request actions only on `teamnebula-ai` repositories. Never act on RS21 repositories. Skip archived repositories.
- Never print secrets. Do not commit environment credentials with a USWDS theme.
