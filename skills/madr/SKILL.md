---
name: madr
description: >-
  Use when recording an architectural or design decision as a Markdown
  Architectural Decision Record (MADR).
---
# Markdown Architectural Decision Records (MADR)

Lightweight ADRs from [adr/madr](https://github.com/adr/madr) (MIT OR CC0-1.0). Homepage: https://adr.github.io/madr/

Latest release: **4.0.0** (2024-09-17, 4:00 AM PT). The default branch `develop` is still maintained (last commit 2026-11-13) but has no newer tagged release — pin templates to the `4.0.0` tag unless the user asks for `develop`.

## Install / verify

No CLI is required. Fetch the official 4.0.0 templates when you need a fresh copy:

```bash
mkdir -p /tmp/madr-4.0.0
curl -fsSL https://raw.githubusercontent.com/adr/madr/4.0.0/template/adr-template.md \
  -o /tmp/madr-4.0.0/adr-template.md
curl -fsSL https://raw.githubusercontent.com/adr/madr/4.0.0/template/adr-template-minimal.md \
  -o /tmp/madr-4.0.0/adr-template-minimal.md
# A bundled copy of the full template is in this skill folder (adr-template.md).
```

Use the **full** template (`adr-template.md`) for decisions that should stick. Use the minimal template only for small, low-risk choices.

## Where to put ADRs

In the target repo, prefer an existing decisions directory. If none exists, use `docs/adr/` and start numbering at `0001`, or continue the repo's existing sequence. Also add the repo's "why we use MADR" note if the project does not already have one (upstream example: `template/0000-use-markdown-architectural-decision-records.md`).

File name: `NNNN-short-title-in-kebab-case.md` (four-digit number).

## Recipe

1. State the problem as a question in **Context and Problem Statement**.
2. List **Decision Drivers** and **Considered Options** (at least two options when they exist).
3. Record the **Decision Outcome**, consequences (good and bad), and how compliance will be confirmed.
4. Fill **Pros and Cons of the Options**. Set `status` to `proposed` until the decision is accepted.
5. Open a review of the ADR. Pull-request actions only on `teamnebula-ai` repositories. Never act on RS21 repositories. Skip archived repositories.

Keep ADRs short and about one decision. Link related ADRs under **More Information**. When a decision is replaced, set the old ADR to `superseded by ADR-NNNN` and add a new file; do not rewrite history in place.

## Safety

- Never paste secrets, private URLs with tokens, or credentials into an ADR.
- Do not name private clients in public repos without sign-off.


## Template (MADR 4.0.0)

```markdown
---
# These are optional metadata elements. Feel free to remove any of them.
status: "{proposed | rejected | accepted | deprecated | … | superseded by ADR-0123"
date: {YYYY-MM-DD when the decision was last updated}
decision-makers: {list everyone involved in the decision}
consulted: {list everyone whose opinions are sought (typically subject-matter experts); and with whom there is a two-way communication}
informed: {list everyone who is kept up-to-date on progress; and with whom there is a one-way communication}
---

# {short title, representative of solved problem and found solution}

## Context and Problem Statement

{Describe the context and problem statement, e.g., in free form using two to three sentences or in the form of an illustrative story. You may want to articulate the problem in form of a question and add links to collaboration boards or issue management systems.}

<!-- This is an optional element. Feel free to remove. -->
## Decision Drivers

* {decision driver 1, e.g., a force, facing concern, …}
* {decision driver 2, e.g., a force, facing concern, …}
* … <!-- numbers of drivers can vary -->

## Considered Options

* {title of option 1}
* {title of option 2}
* {title of option 3}
* … <!-- numbers of options can vary -->

## Decision Outcome

Chosen option: "{title of option 1}", because {justification. e.g., only option, which meets k.o. criterion decision driver | which resolves force {force} | … | comes out best (see below)}.

<!-- This is an optional element. Feel free to remove. -->
### Consequences

* Good, because {positive consequence, e.g., improvement of one or more desired qualities, …}
* Bad, because {negative consequence, e.g., compromising one or more desired qualities, …}
* … <!-- numbers of consequences can vary -->

<!-- This is an optional element. Feel free to remove. -->
### Confirmation

{Describe how the implementation of/compliance with the ADR can/will be confirmed. Are the design that was decided for and its implementation in line with the decision made? E.g., a design/code review or a test with a library such as ArchUnit can help validate this. Not that although we classify this element as optional, it is included in many ADRs.}

<!-- This is an optional element. Feel free to remove. -->
## Pros and Cons of the Options

### {title of option 1}

<!-- This is an optional element. Feel free to remove. -->
{example | description | pointer to more information | …}

* Good, because {argument a}
* Good, because {argument b}
<!-- use "neutral" if the given argument weights neither for good nor bad -->
* Neutral, because {argument c}
* Bad, because {argument d}
* … <!-- numbers of pros and cons can vary -->

### {title of other option}

{example | description | pointer to more information | …}

* Good, because {argument a}
* Good, because {argument b}
* Neutral, because {argument c}
* Bad, because {argument d}
* …

<!-- This is an optional element. Feel free to remove. -->
## More Information

{You might want to provide additional evidence/confidence for the decision outcome here and/or document the team agreement on the decision and/or define when/how this decision the decision should be realized and if/when it should be re-visited. Links to other decisions and resources might appear here as well.}

```
