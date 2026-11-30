---
name: gitleaks
description: >-
  Use when scanning a repo, directory, or git history for secrets with Gitleaks;
  never print secret values.
---
# Gitleaks

Secrets scanner from [gitleaks/gitleaks](https://github.com/gitleaks/gitleaks) (MIT). Latest release: **v8.30.1** (2026-03-20, 7:17 PM PT). Later commits on `master` are mostly GitHub Actions dependency bumps; pin the released tag, not `master`.

## Install (official GitHub release, user-local)

Do not use Homebrew. Official install options also include Docker (`ghcr.io/gitleaks/gitleaks:v8.30.1`) and building from source. Prefer the release tarball with checksum verification:

```bash
VERSION=8.30.1
ARCH=linux_x64    # or linux_arm64
TMP=$(mktemp -d)
cd "$TMP"
curl -fsSL -O "https://github.com/gitleaks/gitleaks/releases/download/v${VERSION}/gitleaks_${VERSION}_${ARCH}.tar.gz"
curl -fsSL -O "https://github.com/gitleaks/gitleaks/releases/download/v${VERSION}/gitleaks_${VERSION}_checksums.txt"
sha256sum -c --ignore-missing "gitleaks_${VERSION}_checksums.txt"
mkdir -p "$HOME/.local/bin"
tar -xzf "gitleaks_${VERSION}_${ARCH}.tar.gz" -C "$HOME/.local/bin" gitleaks
export PATH="$HOME/.local/bin:$PATH"
gitleaks version    # expect 8.30.1
```

## Always redact

Default human output includes the secret value. **Always** pass `--redact` (100% by default). Never paste `Secret:` lines, tokens, or private keys into chat, tickets, or logs.

```bash
# Working tree / directory
gitleaks dir --redact --no-banner --report-format json --report-path /tmp/gitleaks.json .

# Git history of the current repo
gitleaks git --redact --no-banner --report-format json --report-path /tmp/gitleaks-git.json .
```

Exit code is non-zero when findings exist; that is expected, not an installer failure.

## Reporting

For each finding, report only:

- file path
- rule ID
- fingerprint (commit/file/rule/line as Gitleaks prints it)
- start line, if present

Do **not** report the secret, a prefix of the secret, or a "partial redact" (`--redact=20` is not acceptable here). If a report file was written, strip or omit the `Secret` field before sharing it. Delete temp report files that contain raw secrets when the review is done.

The official GitHub Action (`gitleaks/gitleaks-action`) may require a license for organization repos. Prefer this CLI in CI and local checkouts unless that Action is already approved.

## Safety

- Pull-request actions only on `teamnebula-ai` repositories. Never act on RS21 repositories. Skip archived repositories.
- Never print secrets. Redact in all output, including "helpful" snippets and command traces.
- Do not commit `.gitleaks.toml` allowlists that encode live secret values.
