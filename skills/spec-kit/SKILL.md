---
name: spec-kit
description: >-
  Use when turning a request into a specification, plan, and task breakdown with
  GitHub Spec Kit before implementation.
---
# GitHub Spec Kit

Spec-driven development toolkit from [github/spec-kit](https://github.com/github/spec-kit) (MIT). Latest release: **v1.4.5** (2026-11-25, 9:43 AM PT), also published on PyPI as `specify-cli==1.4.5`. Requires Python 3.11+ and an initializer; do not treat it as a reason to skip human review.

Docs: https://github.github.com/spec-kit/

## Install (pinned, brew-free, user-local)

Preferred official source install (if `uv` is available):

```bash
uv tool install specify-cli --from git+https://github.com/github/spec-kit.git@v1.4.5
specify version   # expect 1.4.5
```

PyPI fallback:

```bash
pip install --user specify-cli==1.4.5
export PATH="$HOME/.local/bin:$PATH"
specify version
```

Do not install unpinned (`specify-cli` without a version or tag). If `specify` is already on PATH, compare `specify version` to 1.4.5 and upgrade with the **same** tool that originally installed it (`uv tool install --force …` or `pip install --user --upgrade specify-cli==1.4.5`).

## Init for this environment

There is no first-party "Grok Bot" integration. Spec Kit's `grok` key is **Grok Build**, not this bot. Use agent-neutral scaffolding so init does not hang on a picker:

```bash
# New project
specify init my-project --integration none --non-interactive

# Existing repo (run from the repo root)
specify init --here --integration none --non-interactive
```

`generic` is also valid when you need bring-your-own-agent files. Do not run `specify integration switch grok` unless you have confirmed that "Grok Build" is the intended product.

## Workflow

Spec Kit's slash commands (`/speckit-constitution`, `/speckit-specify`, `/speckit-plan`, `/speckit-tasks`, `/speckit-implement`, `/speckit-converge`, plus clarify / checklist / analyze) are for a connected coding agent. On this box, do the same steps against the generated templates in the repo:

1. Constitution once per project (principles).
2. Specify the feature (what and why).
3. Clarify open questions, then plan the stack and approach.
4. Checklist and tasks. Stop here for assignment and review unless the user asked for implementation.
5. Implement and converge only after the plan is reviewed. Repeat until convergence reports `Converged`.

Use the plan document for engineering planning. Keep ticket tracking in the project's existing tracker; do not invent a second source of truth.

## Safety

- Pull-request actions only on `teamnebula-ai` repositories. Never act on RS21 repositories. Skip archived repositories.
- Never print secrets. Do not commit tokens, `.env` files, or credentials the CLI or templates might mention.
- Do not auto-merge, and do not apply infrastructure changes as part of `implement`.
