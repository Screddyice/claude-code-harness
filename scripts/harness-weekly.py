#!/usr/bin/env python3
"""Weekly local check for Shawn's harness repos.

Fetch and fast-forward main when the tree is clean. Never force, never discard
local changes, never commit or push. Refresh installs, verify model routing and
the pinned Grok binary used by Mission Control, then text a plain summary
through the iMessage bridge.

LaunchAgent: com.screddy.harness-weekly, Monday 8:15 local time (after quiet
hours, 11pm-7am). The weekly skill-sync job should use a later hour (Monday
10:15 suggested) and share ~/.local/state/screddy-weekly/last-notify.json so
two texts are not sent in the same hour.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

HOME = Path.home()
LABEL = "com.screddy.harness-weekly"
NOTIFY_SOURCE = "harness-weekly"
SKILL_SYNC_HINT_HOUR = "10:15"
STATE_DIR = HOME / ".local/state/harness-weekly"
WEEKLY_STATE = HOME / ".local/state/screddy-weekly"
NOTIFY_MARK = WEEKLY_STATE / "last-notify.json"
TOOLS_DIR = HOME / ".screddys-ide/tools/harness-weekly"
PINNED_GROK = HOME / ".screddys-ide/tools/grok-pinned/grok-1.0.96"
IDE_SETTINGS = HOME / ".screddys-ide/userdata/settings.json"
BRIDGE_CONFIG = HOME / ".screddys-ide/imessage-bridge.json"
MODEL_ROUTING_INSTALL = (
    HOME / "projects/SRC/claude-code-harness/scripts/install-model-routing.py"
)
SYNC_CURSOR = HOME / "projects/SRC/claude-code-harness/scripts/sync-cursor.py"
SMART_AGENTS_LAUNCHER = (
    HOME / "projects/SRC/smart-agents/plugin/bin/smart-agents-mcp"
)
TMN_LATEST = HOME / "TeamNebula/teamnebula/repos/tmn-skills-latest"
MAX_NOTIFY_CHARS = 480
NOTIFY_CAP_SECONDS = 3600

# Subcommands this script is allowed to pass to git. No force, reset, clean,
# checkout, commit, push, or rebase.
GIT_ALLOWED = {
    "fetch",
    "status",
    "rev-parse",
    "rev-list",
    "merge",
    "symbolic-ref",
    "diff",
    "log",
    "remote",
    "show-ref",
    "describe",
}

UPDATE_REPOS = [
    ("Claude Code harness", HOME / "projects/SRC/claude-code-harness", "claude-code-harness"),
    ("smart-agents", HOME / "projects/SRC/smart-agents", "smart-agents"),
    ("Codex harness", HOME / "projects/SRC/codex-harness", "codex-harness"),
    ("Team Nebula skills", HOME / "projects/TMN/tmn-skills", "tmn-skills"),
    ("Team Nebula skills install copy", TMN_LATEST, "tmn-skills-install"),
]

# Inspect only. Never fetch, merge, or refresh these.
REPORT_REPOS = [
    ("older Team Nebula skills checkout", HOME / "TeamNebula/teamnebula/repos/tmn-skills-main"),
    ("other Team Nebula skills checkout", HOME / "TeamNebula/teamnebula/repos/tmn-skills"),
]

DRAFT_REPOS = [
    ("smart-agents", "Screddyice/smart-agents"),
    ("Claude Code harness", "Screddyice/claude-code-harness"),
    ("Codex harness", "Screddyice/codex-harness"),
    ("Team Nebula skills", "teamnebula-ai/tmn-skills"),
]

SKILL_LINK_DIRS = [
    HOME / ".cursor/skills",
    HOME / ".agents/skills",
    HOME / ".claude/skills",
]


def log(message: str) -> None:
    print(redact(message), flush=True)


def redact(text: str) -> str:
    """Strip tokens, bearer headers, and notify URLs from log lines."""
    text = re.sub(r"https?://127\.0\.0\.1:\d+/bluebubbles/[^/\s]+", "http://127.0.0.1:*/bluebubbles/<redacted>", text)
    text = re.sub(r"(webhookToken|Authorization|Bearer|token|api[_-]?key)[\"']?\s*[:=]\s*[\"']?[^\\s\"']+", r"\1=<redacted>", text, flags=re.I)
    text = re.sub(r"\b(ghp|gho|ghu|ghs|github_pat|sk-|nebos_sk_|xox[baprs]-)[A-Za-z0-9._\-]{8,}", "<redacted>", text)
    return text


def run(cmd, cwd=None, timeout=120, check=False, env=None):
    out = subprocess.run(
        cmd,
        cwd=cwd,
        timeout=timeout,
        check=False,
        capture_output=True,
        text=True,
        env=env,
    )
    if check and out.returncode != 0:
        raise subprocess.CalledProcessError(out.returncode, cmd, out.stdout, out.stderr)
    return out


def git(repo: Path, *args: str, timeout=120):
    if not args or args[0] not in GIT_ALLOWED:
        raise ValueError(f"git subcommand not allowed: {args[:1]}")
    joined = " ".join(args)
    if re.search(r"(^|\s)(-f|--force|--hard|--force-with-lease)(\s|$)", joined):
        raise ValueError("refusing a git flag that can discard work")
    if args[0] == "merge" and "--ff-only" not in args:
        raise ValueError("merge is only allowed with --ff-only")
    if args[0] == "fetch" and any(a.startswith("+") for a in args):
        raise ValueError("refusing a forced fetch refspec")
    return run(["git", *args], cwd=repo, timeout=timeout)


@dataclass
class RepoResult:
    label: str
    path: Path
    ok: bool = True
    updated: bool = False
    skipped: str | None = None
    detail: str = ""
    dirty: bool = False
    stale: bool = False
    detached: bool = False
    behind: int = 0
    ahead: int = 0
    dirty_names: list[str] = field(default_factory=list)


@dataclass
class Report:
    repos: list[RepoResult] = field(default_factory=list)
    extras: list[RepoResult] = field(default_factory=list)
    routing_ok: bool | None = None
    routing_detail: str = ""
    grok_ok: bool | None = None
    grok_detail: str = ""
    installs: list[str] = field(default_factory=list)
    install_errors: list[str] = field(default_factory=list)
    draft_titles: list[str] = field(default_factory=list)
    draft_error: str = ""
    missing_keys: list[str] = field(default_factory=list)
    changed: bool = False
    needs: list[str] = field(default_factory=list)
    message: str = ""
    notify_status: str = ""


def is_git(repo: Path) -> bool:
    return (repo / ".git").exists() or (repo / ".git").is_file()


def porcelain(repo: Path) -> str:
    out = git(repo, "status", "--porcelain")
    return out.stdout


def current_branch(repo: Path) -> str | None:
    out = git(repo, "symbolic-ref", "--quiet", "--short", "HEAD")
    if out.returncode != 0:
        return None
    return out.stdout.strip() or None


def ahead_behind(repo: Path, upstream: str = "origin/main") -> tuple[int, int]:
    out = git(repo, "rev-list", "--left-right", "--count", f"HEAD...{upstream}")
    if out.returncode != 0:
        return (0, 0)
    parts = out.stdout.strip().split()
    if len(parts) != 2:
        return (0, 0)
    return int(parts[0]), int(parts[1])


def dirty_skill_names(porcelain_text: str) -> list[str]:
    names = []
    for line in porcelain_text.splitlines():
        path = line[3:].strip() if len(line) > 3 else line
        if "tmn-pager" in path and "pager" not in names:
            names.append("pager-skill")
        elif path and path not in names:
            # keep a short, path-free hint
            base = Path(path.split(" -> ")[0]).name
            if base and base not in names:
                names.append(base)
    return names[:8]


def inspect_repo(label: str, path: Path, fetch: bool) -> RepoResult:
    result = RepoResult(label=label, path=path)
    if not path.exists():
        result.ok = False
        result.skipped = "missing"
        result.detail = "checkout is missing"
        return result
    if not is_git(path):
        result.ok = False
        result.skipped = "not a git checkout"
        result.detail = "not a git checkout"
        return result
    if fetch:
        fetched = git(path, "fetch", "origin", timeout=180)
        if fetched.returncode != 0:
            result.ok = False
            result.detail = "fetch failed"
            return result
    status = porcelain(path)
    result.dirty = bool(status.strip())
    result.dirty_names = dirty_skill_names(status) if result.dirty else []
    branch = current_branch(path)
    if branch is None:
        result.detached = True
    ahead, behind = ahead_behind(path)
    result.ahead = ahead
    result.behind = behind
    result.stale = behind > 0 or result.detached
    return result


def fast_forward(label: str, path: Path, dry_run: bool) -> RepoResult:
    # Dry-run still fetches so the behind count is accurate, but never merges.
    result = inspect_repo(label, path, fetch=True)
    if result.skipped or not result.ok:
        return result
    if result.dirty:
        result.skipped = "dirty"
        result.detail = "has local changes; left alone"
        return result
    if result.detached or current_branch(path) != "main":
        result.skipped = "not on main"
        result.detail = "not on main; left alone"
        result.stale = True
        return result
    if result.ahead and result.behind:
        result.skipped = "diverged"
        result.detail = "has local commits and is behind; left alone (no force)"
        return result
    if result.ahead and not result.behind:
        result.skipped = "ahead"
        result.detail = "has local commits not on the remote; left alone"
        return result
    if result.behind == 0:
        result.detail = "already up to date"
        return result
    if dry_run:
        result.detail = f"would fast-forward {result.behind} commit(s)"
        return result
    merged = git(path, "merge", "--ff-only", "origin/main")
    if merged.returncode != 0:
        result.ok = False
        result.skipped = "fast-forward failed"
        result.detail = "fast-forward was refused; left alone"
        return result
    result.updated = True
    result.detail = f"fast-forwarded {result.behind} commit(s)"
    result.behind = 0
    result.stale = False
    return result


def inspect_only(label: str, path: Path) -> RepoResult:
    """Look at a leftover checkout without fetching or changing it."""
    result = RepoResult(label=label, path=path)
    if not path.exists() or not is_git(path):
        result.skipped = "missing"
        return result
    # A fetch would update refs; use whatever origin/main this checkout already has.
    status = porcelain(path)
    result.dirty = bool(status.strip())
    result.dirty_names = dirty_skill_names(status) if result.dirty else []
    branch = current_branch(path)
    if branch is None:
        result.detached = True
        result.stale = True
    ahead, behind = ahead_behind(path)
    result.ahead = ahead
    result.behind = behind
    if behind > 0:
        result.stale = True
    result.detail = "left alone"
    if result.detached:
        result.detail = "detached and left alone"
    if result.dirty:
        result.skipped = "dirty"
    return result


def refresh_skill_links(dry_run: bool) -> list[str]:
    notes = []
    install = TMN_LATEST / "install.sh"
    if not install.is_file():
        return ["skills install script is missing from the live copy"]
    for dest in SKILL_LINK_DIRS:
        if dry_run:
            check = run(["bash", str(install), "--check"], cwd=TMN_LATEST, env={**os.environ, "SKILLS_DIR": str(dest)})
            if check.returncode != 0:
                notes.append(f"skill links in {dest.name} need a refresh")
            continue
        out = run(["bash", str(install)], cwd=TMN_LATEST, env={**os.environ, "SKILLS_DIR": str(dest)})
        if out.returncode != 0:
            notes.append(f"skill link refresh failed for {dest.name}")
        else:
            notes.append(f"refreshed skill links in {dest.name}")
    return notes


def refresh_plugin_cache(dry_run: bool) -> list[str]:
    notes = []
    claude = shutil.which("claude")
    if not claude:
        return ["Claude CLI is not on PATH; plugin cache not refreshed"]
    if dry_run:
        return ["would refresh the Claude smart-agents plugin cache"]
    market = run([claude, "plugin", "marketplace", "update", "smart-agents"], timeout=180)
    if market.returncode != 0:
        notes.append("smart-agents marketplace update had a problem")
    else:
        notes.append("updated the smart-agents marketplace cache")
    upd = run([claude, "plugin", "update", "smart-agents@smart-agents", "-y", "--json"], timeout=180)
    if upd.returncode != 0:
        # Already current is not a failure we need to escalate.
        text = (upd.stdout + " " + upd.stderr).lower()
        if "already" in text or "up to date" in text or "no update" in text:
            notes.append("smart-agents plugin was already current")
        else:
            notes.append("smart-agents plugin update had a problem")
    else:
        notes.append("refreshed the smart-agents plugin")
    return notes


def refresh_mcp_launcher() -> list[str]:
    notes = []
    if not SMART_AGENTS_LAUNCHER.is_file():
        return ["smart-agents MCP launcher is missing"]
    if not os.access(SMART_AGENTS_LAUNCHER, os.X_OK):
        try:
            SMART_AGENTS_LAUNCHER.chmod(SMART_AGENTS_LAUNCHER.stat().st_mode | 0o111)
            notes.append("restored execute permission on the MCP launcher")
        except OSError:
            notes.append("MCP launcher is not executable")
            return notes
    # Confirm Cursor and Codex still point at this launcher, without logging env.
    cursor_ok = False
    cursor = HOME / ".cursor/mcp.json"
    if cursor.is_file():
        try:
            data = json.loads(cursor.read_text())
            servers = data.get("mcpServers") or {}
            cfg = servers.get("corpus") or {}
            args = [str(a) for a in (cfg.get("args") or [])]
            cursor_ok = str(SMART_AGENTS_LAUNCHER) in args or str(cfg.get("command") or "") == str(SMART_AGENTS_LAUNCHER)
        except (OSError, json.JSONDecodeError):
            cursor_ok = False
    if cursor_ok:
        notes.append("Cursor still points at the smart-agents MCP launcher")
    else:
        notes.append("Cursor is not pointing at the smart-agents MCP launcher")
    codex = HOME / ".codex/config.toml"
    if codex.is_file():
        try:
            text = codex.read_text()
        except OSError:
            text = ""
        if str(SMART_AGENTS_LAUNCHER) in text:
            notes.append("Codex still points at the smart-agents MCP launcher")
        else:
            notes.append("Codex is not pointing at the smart-agents MCP launcher")
    return notes


def check_model_routing() -> tuple[bool, str]:
    if not MODEL_ROUTING_INSTALL.is_file():
        return False, "model routing installer is missing"
    out = run([sys.executable, str(MODEL_ROUTING_INSTALL), "--check"], timeout=60)
    if out.returncode == 0:
        return True, "model routing is installed"
    return False, "model routing check failed"


def check_grok_pin() -> tuple[bool, str]:
    if not PINNED_GROK.is_file():
        return False, "pinned Grok binary is missing"
    if not os.access(PINNED_GROK, os.X_OK):
        return False, "pinned Grok binary is not executable"
    ver = run([str(PINNED_GROK), "--version"], timeout=20)
    version_text = ver.stdout.strip() or ver.stderr.strip()
    if ver.returncode != 0 or "1.0.96" not in version_text:
        return False, "pinned Grok is not reporting version 1.0.96"
    if not IDE_SETTINGS.is_file():
        return False, "Mission Control settings are missing"
    try:
        settings = json.loads(IDE_SETTINGS.read_text())
        path = (
            settings.get("providerInstances", {})
            .get("grok", {})
            .get("config", {})
            .get("binaryPath")
        )
    except (OSError, json.JSONDecodeError, AttributeError):
        return False, "could not read the Grok binary path from Mission Control settings"
    if path != str(PINNED_GROK):
        return False, "Mission Control is not using the pinned Grok binary"
    return True, "Mission Control is using the pinned Grok 1.0.96"


def list_draft_prs() -> tuple[list[str], str]:
    gh = shutil.which("gh")
    if not gh:
        return [], "could not check draft pull requests (gh not on PATH)"
    titles = []
    for _label, repo in DRAFT_REPOS:
        out = run(
            [gh, "pr", "list", "--repo", repo, "--state", "open", "--limit", "50",
             "--json", "title,isDraft"],
            timeout=60,
        )
        if out.returncode != 0:
            return titles, "could not check draft pull requests on every repo"
        try:
            rows = json.loads(out.stdout or "[]")
        except json.JSONDecodeError:
            return titles, "could not read draft pull request list"
        for row in rows:
            if row.get("isDraft") and row.get("title"):
                titles.append(str(row["title"]).strip())
    return titles, ""


def missing_env_keys() -> list[str]:
    """Return env key NAMES only. Never values."""
    keys = []
    if not SYNC_CURSOR.is_file():
        return keys
    out = run([sys.executable, str(SYNC_CURSOR), "check"], timeout=60)
    # The sync script already redacts values. Parse key names from its wording.
    for line in (out.stdout + "\n" + out.stderr).splitlines():
        m = re.search(r"variable ([A-Z][A-Z0-9_]*) whose value is not in", line)
        if m:
            name = m.group(1)
            if name not in keys:
                keys.append(name)
        m = re.search(r"missing ([A-Z][A-Z0-9_]*)", line)
        if m:
            name = m.group(1)
            if name not in keys:
                keys.append(name)
    return keys


def plain_join(items: list[str]) -> str:
    if not items:
        return ""
    if len(items) == 1:
        return items[0]
    if len(items) == 2:
        return f"{items[0]} and {items[1]}"
    return ", ".join(items[:-1]) + f", and {items[-1]}"


def draft_summary(titles: list[str]) -> str:
    if not titles:
        return ""
    n = len(titles)
    words = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five"}
    count = words.get(n, str(n))
    lowered = " ".join(titles).lower()
    hints = []
    if "corpus_judge" in lowered or "corpus judge" in lowered:
        hints.append("a corpus judge tool")
    design = sum(1 for t in titles if any(s in t.lower() for s in ("banner", "shape language", "tmn-design", "design")))
    if design == 1:
        hints.append("a design update")
    elif design > 1:
        hints.append("two design updates" if design == 2 else "design updates")
    if hints:
        return f"{count} draft PRs still open ({plain_join(hints)})"
    return f"{count} draft PR{'s' if n != 1 else ''} still open"


def leftover_need(report: Report) -> str | None:
    extras = report.extras
    dirty_pager = any("pager-skill" in r.dirty_names or "pager" in r.dirty_names for r in extras)
    stale_extras = [r for r in extras if r.stale or r.detached]
    dirty_primary = any(r.dirty for r in report.repos)
    if stale_extras and dirty_pager:
        if len(stale_extras) > 1:
            return (
                "two older skills checkouts are behind; one has unsaved pager-skill edits "
                "I left alone — tell me if you want those kept or dropped"
            )
        return (
            "an older skills checkout is behind and has unsaved pager-skill edits "
            "I left alone — tell me if you want those kept or dropped"
        )
    if len(stale_extras) > 1:
        return "two older skills checkouts are behind; I left them alone"
    if stale_extras:
        return "an older skills checkout is behind; I left it alone"
    if dirty_primary:
        return "a harness checkout has unsaved local changes I left alone"
    return None


def compose_message(report: Report) -> str:
    updated = []
    for r in report.repos:
        name = r.label.replace(" install copy", "")
        if r.updated and name not in updated:
            updated.append(name)

    needs: list[str] = []
    leftover = leftover_need(report)
    if leftover:
        needs.append(leftover)
    if any(r.skipped == "diverged" for r in report.repos):
        needs.append("a harness checkout has local commits and is also behind, so I did not force it forward")
    if report.draft_titles:
        needs.append(draft_summary(report.draft_titles))
    elif report.draft_error:
        needs.append("I could not check for open draft pull requests")
    if "API_TOKEN" in report.missing_keys:
        needs.append("the Hostinger connection is still missing its API token")
    other_keys = [k for k in report.missing_keys if k != "API_TOKEN"]
    if other_keys:
        needs.append("these env keys are still missing: " + plain_join(other_keys))
    if report.routing_ok is False:
        needs.append("the model router check failed")
    if report.grok_ok is False:
        needs.append("Mission Control's pinned Grok needs attention")
    if any(
        "MCP launcher" in n and ("missing" in n or "not pointing" in n or "not executable" in n)
        for n in report.installs + report.install_errors
    ):
        needs.append("the Codex or Cursor MCP launcher needs a look")
    if any("plugin" in n and "problem" in n for n in report.installs + report.install_errors):
        needs.append("the Claude smart-agents plugin cache did not refresh cleanly")

    report.needs = needs
    report.changed = bool(updated) or any(
        "refreshed" in n or "updated the" in n or "restored execute" in n for n in report.installs
    )

    if not report.changed and not needs:
        return "Weekly harness check: all good. Nothing needs you."

    checked = "I checked the Claude Code harness, smart-agents, the Codex harness, and the Team Nebula skills."
    if updated:
        pulled = f"I pulled the latest for {plain_join(updated)} and refreshed the installs."
        pulled_short = f"I pulled the latest for {plain_join(updated)}."
    else:
        pulled = "All four already matched the latest main, so nothing needed a pull."
        pulled_short = "Nothing needed a pull."
    verified = ""
    if report.routing_ok and report.grok_ok:
        verified = "Model routing and the pinned Grok are still good."
    elif report.routing_ok:
        verified = "The model router is still good."
    elif report.grok_ok:
        verified = "Mission Control's pinned Grok is still good."
    needs_you = "Needs you: " + "; ".join(needs) + "." if needs else "Nothing needs you."

    def pack(parts: list[str]) -> str:
        return " ".join(p for p in parts if p)

    candidates = [
        pack(["Weekly harness check:", checked, pulled, verified, needs_you]),
        pack(["Weekly harness check:", checked, pulled_short, verified, needs_you]),
        pack(["Weekly harness check:", checked, verified, needs_you]),
        pack(["Weekly harness check:", pulled_short, verified, needs_you]),
        pack(["Weekly harness check:", verified, needs_you]),
        pack(["Weekly harness check:", needs_you]),
    ]
    for text in candidates:
        if len(text) <= MAX_NOTIFY_CHARS:
            return text
    # Last resort: keep the needs list, trimmed on a word boundary.
    text = candidates[-1]
    return text[: MAX_NOTIFY_CHARS - 1].rsplit(" ", 1)[0] + "…"


def notify_url() -> str | None:
    if not BRIDGE_CONFIG.is_file():
        return None
    try:
        cfg = json.loads(BRIDGE_CONFIG.read_text())
    except (OSError, json.JSONDecodeError):
        return None
    token = cfg.get("webhookToken")
    if not token:
        return None
    host = cfg.get("listenHost") or "127.0.0.1"
    port = cfg.get("listenPort") or 4319
    return f"http://{host}:{port}/bluebubbles/{token}/notify"


def last_notify() -> dict | None:
    if not NOTIFY_MARK.is_file():
        return None
    try:
        return json.loads(NOTIFY_MARK.read_text())
    except (OSError, json.JSONDecodeError):
        return None


def write_notify_mark(source: str) -> None:
    WEEKLY_STATE.mkdir(parents=True, exist_ok=True)
    tmp = NOTIFY_MARK.with_suffix(".json.tmp")
    payload = {"source": source, "sent_at": datetime.now().astimezone().isoformat()}
    tmp.write_text(json.dumps(payload) + "\n")
    tmp.chmod(0o600)
    tmp.replace(NOTIFY_MARK)


def seconds_since_other_notify() -> float | None:
    mark = last_notify()
    if not mark:
        return None
    if mark.get("source") == NOTIFY_SOURCE:
        return None
    raw = mark.get("sent_at")
    if not raw:
        return None
    try:
        sent = datetime.fromisoformat(str(raw))
        if sent.tzinfo is None:
            sent = sent.replace(tzinfo=datetime.now().astimezone().tzinfo)
    except ValueError:
        return None
    return (datetime.now().astimezone() - sent).total_seconds()


def wait_for_notify_window() -> None:
    elapsed = seconds_since_other_notify()
    if elapsed is None or elapsed >= NOTIFY_CAP_SECONDS:
        return
    wait = int(NOTIFY_CAP_SECONDS - elapsed) + 5
    # Cap so a launchd job cannot hang all morning if the mark is stale in a surprising way.
    wait = max(5, min(wait, 70 * 60))
    log(f"another weekly text went out in the last hour; waiting {wait}s so they do not overlap")
    time.sleep(wait)


def send_notify(text: str) -> str:
    url = notify_url()
    if not url:
        return "notify skipped: bridge config missing"
    wait_for_notify_window()
    body = json.dumps({"text": text, "source": NOTIFY_SOURCE}).encode()
    req = urllib.request.Request(url, data=body, method="POST", headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read().decode("utf-8", "replace")
            try:
                payload = json.loads(raw) if raw else {}
            except json.JSONDecodeError:
                payload = {}
            status = f"sent ({resp.status}" + (f", {payload.get('status')}" if payload.get("status") else "") + ")"
            write_notify_mark(NOTIFY_SOURCE)
            return status
    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", "replace")[:200]
        detail = redact(detail)
        return f"notify failed: HTTP {error.code} {detail}"
    except Exception as error:  # noqa: BLE001 — report any transport error without leaking the URL
        return f"notify failed: {type(error).__name__}"


def copy_self_into_tools() -> None:
    """Keep the durable tools copy in step with the repo after a clean fast-forward."""
    src = HOME / "projects/SRC/claude-code-harness/scripts/harness-weekly.py"
    dest = TOOLS_DIR / "harness-weekly.py"
    if not src.is_file():
        return
    if dest.resolve() == src.resolve():
        return
    if dest.is_file() and dest.read_bytes() == src.read_bytes():
        return
    TOOLS_DIR.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dest)
    dest.chmod(0o755)
    plist_src = HOME / "projects/SRC/claude-code-harness/scripts/com.screddy.harness-weekly.plist"
    plist_dest = TOOLS_DIR / "com.screddy.harness-weekly.plist"
    if plist_src.is_file():
        shutil.copy2(plist_src, plist_dest)


def run_check(dry_run: bool, do_notify: bool) -> Report:
    report = Report()
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    WEEKLY_STATE.mkdir(parents=True, exist_ok=True)

    for label, path, _key in UPDATE_REPOS:
        log(f"checking {label}")
        result = fast_forward(label, path, dry_run=dry_run)
        report.repos.append(result)
        log(f"  {result.detail or result.skipped or 'ok'}")

    for label, path in REPORT_REPOS:
        result = inspect_only(label, path)
        if result.skipped == "missing":
            continue
        report.extras.append(result)
        log(f"leftover {label}: dirty={result.dirty} stale={result.stale} behind={result.behind} (left alone)")

    report.installs.extend(refresh_skill_links(dry_run=dry_run))
    report.installs.extend(refresh_plugin_cache(dry_run=dry_run))
    report.installs.extend(refresh_mcp_launcher())
    for note in report.installs:
        log(note)

    report.routing_ok, report.routing_detail = check_model_routing()
    log(report.routing_detail)
    report.grok_ok, report.grok_detail = check_grok_pin()
    log(report.grok_detail)

    report.draft_titles, report.draft_error = list_draft_prs()
    if report.draft_titles:
        log(f"open draft pull requests: {len(report.draft_titles)}")
    elif report.draft_error:
        log(report.draft_error)

    report.missing_keys = missing_env_keys()
    if report.missing_keys:
        log("missing env key names: " + ", ".join(report.missing_keys))

    if not dry_run:
        copy_self_into_tools()

    report.message = compose_message(report)
    log("message: " + report.message)
    if do_notify and not dry_run:
        report.notify_status = send_notify(report.message)
        log(report.notify_status)
    else:
        report.notify_status = "notify skipped"
    return report


def install_launchd() -> None:
    TOOLS_DIR.mkdir(parents=True, exist_ok=True)
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    self = Path(__file__).resolve()
    dest = TOOLS_DIR / "harness-weekly.py"
    if self != dest.resolve():
        shutil.copy2(self, dest)
        dest.chmod(0o755)
    plist_path = HOME / "Library/LaunchAgents" / f"{LABEL}.plist"
    tools_plist = TOOLS_DIR / f"{LABEL}.plist"
    python = "/usr/bin/python3" if Path("/usr/bin/python3").exists() else sys.executable
    body = PLIST_TEMPLATE.format(home=HOME, python=python, script=dest, state=STATE_DIR, tools=TOOLS_DIR)
    tools_plist.write_text(body)
    plist_path.write_text(body)
    uid = os.getuid()
    domain = f"gui/{uid}/{LABEL}"
    run(["launchctl", "bootout", domain], timeout=30)
    loaded = run(["launchctl", "bootstrap", f"gui/{uid}", str(plist_path)], timeout=30)
    if loaded.returncode != 0 and "Already loaded" not in (loaded.stderr + loaded.stdout):
        # Older macOS
        loaded = run(["launchctl", "load", "-w", str(plist_path)], timeout=30)
    enabled = run(["launchctl", "enable", domain], timeout=30)
    printed = run(["launchctl", "print", domain], timeout=30)
    if printed.returncode != 0:
        listed = run(["launchctl", "list", LABEL], timeout=30)
        log(listed.stdout or listed.stderr or "launchctl list returned no output")
    else:
        # Print only schedule-related lines, never env values.
        for line in printed.stdout.splitlines():
            if any(s in line for s in ("label =", "state =", "runs =", "Hour", "Minute", "Weekday", "program =", "path =", "inactive", "scheduled")):
                log(line.strip())
    log(f"installed {LABEL}")


PLIST_TEMPLATE = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<!--
  Weekly harness repo check. Monday 8:15 local time (after quiet hours, 11pm-7am).
  The weekly skill-sync job should run in a later hour (Monday 10:15 suggested)
  and share ~/.local/state/screddy-weekly/last-notify.json so two texts are not
  sent in the same hour.
-->
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>com.screddy.harness-weekly</string>
  <key>ProgramArguments</key>
  <array>
    <string>{python}</string>
    <string>{script}</string>
  </array>
  <key>EnvironmentVariables</key>
  <dict>
    <key>HOME</key>
    <string>{home}</string>
    <key>PATH</key>
    <string>/opt/homebrew/bin:/usr/local/bin:{home}/.local/bin:/usr/bin:/bin:/usr/sbin:/sbin</string>
    <key>GIT_TERMINAL_PROMPT</key>
    <string>0</string>
  </dict>
  <key>RunAtLoad</key>
  <false/>
  <key>StartCalendarInterval</key>
  <dict>
    <key>Weekday</key>
    <integer>1</integer>
    <key>Hour</key>
    <integer>8</integer>
    <key>Minute</key>
    <integer>15</integer>
  </dict>
  <key>StandardOutPath</key>
  <string>{state}/launchd.out.log</string>
  <key>StandardErrorPath</key>
  <string>{state}/launchd.err.log</string>
  <key>WorkingDirectory</key>
  <string>{tools}</string>
  <key>LowPriorityIO</key>
  <true/>
  <key>Nice</key>
  <integer>5</integer>
</dict>
</plist>
"""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Weekly local harness repo check")
    parser.add_argument("--dry-run", action="store_true", help="fetch and report only; do not merge, refresh, or text")
    parser.add_argument("--no-notify", action="store_true", help="run the check without texting")
    parser.add_argument("--install", action="store_true", help="install or refresh the LaunchAgent and exit")
    args = parser.parse_args(argv)
    if args.install:
        install_launchd()
        return 0
    report = run_check(dry_run=args.dry_run, do_notify=not args.no_notify and not args.dry_run)
    return 0 if report.routing_ok is not False and report.grok_ok is not False else 1


if __name__ == "__main__":
    sys.exit(main())
