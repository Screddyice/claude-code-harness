---
name: trivy
description: >-
  Use when running Trivy vulnerability, misconfiguration, secret, or SBOM scans
  for backend, infra, or CI work.
---
# Trivy

Scanner for vulnerabilities, misconfigurations, secrets, and SBOMs from [aquasecurity/trivy](https://github.com/aquasecurity/trivy) (Apache-2.0). Latest release: **v0.76.2** (2026-11-05, 4:50 AM PT). Docs: https://trivy.dev

Use Trivy as the scanner. Follow the project's hardening / response playbook for what to do with findings. Do not auto-fail unrelated repos without an agreed policy.

## Install (official GitHub release, user-local)

Do **not** use the official `contrib/install.sh` via `curl | sh`. That script is labeled Official, but it is designed to be piped to a shell, defaults toward `/usr/local/bin` when invoked the documented way (`sudo sh -s -- -b /usr/local/bin`), and downloads the tarball through `https://get.trivy.dev/trivy?...&client=…` (install-script download tracking). Checksums still come from GitHub Releases.

Preferred: download the release tarball and checksums from GitHub, verify, and install to `~/.local/bin`.

```bash
VERSION=0.76.2
TAG=v0.76.2
ARCH=Linux-64bit   # or Linux-ARM64
TMP=$(mktemp -d)
cd "$TMP"
curl -fsSL -O "https://github.com/aquasecurity/trivy/releases/download/${TAG}/trivy_${VERSION}_${ARCH}.tar.gz"
curl -fsSL -O "https://github.com/aquasecurity/trivy/releases/download/${TAG}/trivy_${VERSION}_checksums.txt"
sha256sum -c --ignore-missing "trivy_${VERSION}_checksums.txt"
mkdir -p "$HOME/.local/bin"
tar -xzf "trivy_${VERSION}_${ARCH}.tar.gz" -C "$HOME/.local/bin" trivy
export PATH="$HOME/.local/bin:$PATH"
trivy version    # expect 0.76.2
```

Trivy needs network on first run (and periodically) to update its vulnerability database.

## Recipes

Scan a repo or filesystem (typical pre-merge / CI use):

```bash
trivy fs --scanners vuln,misconfig,secret --severity HIGH,CRITICAL --format table .
trivy fs --scanners vuln,misconfig,secret --format json --output /tmp/trivy-fs.json .
```

Scan a container image:

```bash
trivy image --severity HIGH,CRITICAL --format table "$IMAGE"
```

Scan IaC / config:

```bash
trivy config --severity HIGH,CRITICAL .
```

SBOM:

```bash
trivy fs --format cyclonedx --output /tmp/sbom.cdx.json .
```

## Reporting

Summarize path, vulnerability or rule ID, severity, and fixed version when present. If the secret scanner hits, report only the file path and rule name — **never the secret value**. Redact any credential-like strings in copied output.

## Safety

- Pull-request actions only on `teamnebula-ai` repositories. Never act on RS21 repositories. Skip archived repositories.
- Never print secrets, tokens, or private keys.
- Do not upload scan outputs that may contain secret values to public gists or tickets without redaction.
