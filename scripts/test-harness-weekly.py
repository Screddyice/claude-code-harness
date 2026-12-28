#!/usr/bin/env python3
"""Offline tests for scripts/harness-weekly.py. Never talks to the real Mac, git remotes, or the iMessage bridge."""
from __future__ import annotations

import importlib.util
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
# Support both the repo path (scripts/test-harness-weekly.py) and the workspace copy.
candidates = [
    HERE / "harness-weekly.py",
    HERE / "harness-weekly" / "harness-weekly.py",
]
MODULE_PATH = next((p for p in candidates if p.is_file()), None)
if MODULE_PATH is None:
    raise SystemExit("could not find harness-weekly.py next to this test")

spec = importlib.util.spec_from_file_location("harness_weekly", MODULE_PATH)
hw = importlib.util.module_from_spec(spec)
assert spec.loader is not None
sys.modules["harness_weekly"] = hw
spec.loader.exec_module(hw)

failures = []


def check(name, cond, detail=""):
    print(("  ok   " if cond else "  FAIL ") + name + (f" — {detail}" if detail and not cond else ""))
    if not cond:
        failures.append(name)


def git_init_with_main(path: Path):
    subprocess.run(["git", "init", "-b", "main", str(path)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(path), "config", "user.email", "test@example.com"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(path), "config", "user.name", "Test"], check=True, capture_output=True)
    (path / "README").write_text("one\n")
    subprocess.run(["git", "-C", str(path), "add", "README"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(path), "commit", "-m", "init"], check=True, capture_output=True)


def bare_clone_setup():
    """origin/main is ahead of a clean local main; local is a clone of an older commit."""
    tmp = Path(tempfile.mkdtemp())
    upstream = tmp / "upstream"
    git_init_with_main(upstream)
    local = tmp / "local"
    subprocess.run(["git", "clone", str(upstream), str(local)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(local), "config", "user.email", "test@example.com"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(local), "config", "user.name", "Test"], check=True, capture_output=True)
    (upstream / "README").write_text("two\n")
    subprocess.run(["git", "-C", str(upstream), "add", "README"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(upstream), "commit", "-m", "ahead"], check=True, capture_output=True)
    return tmp, local, upstream


# 1. git wrapper refuses destructive commands
for args in [
    ("reset", "--hard", "HEAD"),
    ("clean", "-fd"),
    ("push", "origin", "main"),
    ("commit", "-am", "x"),
    ("checkout", "main"),
    ("fetch", "origin", "+refs/heads/main:refs/heads/main"),
    ("merge", "origin/main"),
]:
    raised = False
    try:
        hw.git(Path("."), *args)
    except ValueError:
        raised = True
    check(f"git wrapper refuses {' '.join(args[:2])}", raised)

# 2. dirty tree is left alone, even when behind
tmp, local, upstream = bare_clone_setup()
(local / "README").write_text("local edit\n")
# fetch so behind is visible
hw.git(local, "fetch", "origin")
result = hw.fast_forward("test repo", local, dry_run=False)
check("dirty checkout is skipped", result.skipped == "dirty" and not result.updated)
check("dirty checkout still has the local edit", (local / "README").read_text() == "local edit\n")
# still behind, not merged
behind = hw.ahead_behind(local)[1]
check("dirty checkout stayed behind", behind == 1)

# 3. clean checkout fast-forwards with --ff-only only
tmp, local, upstream = bare_clone_setup()
result = hw.fast_forward("test repo", local, dry_run=False)
check("clean checkout fast-forwards", result.updated and result.behind == 0)
check("clean checkout now has upstream content", (local / "README").read_text() == "two\n")

# 4. dry-run does not merge
tmp, local, upstream = bare_clone_setup()
before = (local / "README").read_text()
result = hw.fast_forward("test repo", local, dry_run=True)
check("dry-run reports the lag", "would fast-forward" in result.detail)
check("dry-run does not merge", not result.updated and (local / "README").read_text() == before)

# 5. diverged history is not forced
tmp, local, upstream = bare_clone_setup()
(local / "README").write_text("side\n")
subprocess.run(["git", "-C", str(local), "add", "README"], check=True, capture_output=True)
subprocess.run(["git", "-C", str(local), "commit", "-m", "side"], check=True, capture_output=True)
hw.git(local, "fetch", "origin")
result = hw.fast_forward("test repo", local, dry_run=False)
check("diverged checkout is left alone", result.skipped == "diverged" and not result.updated)
check("diverged checkout kept its commit", (local / "README").read_text() == "side\n")

# 6. compose_message: all good is short and has no paths/ids/links
report = hw.Report(
    repos=[
        hw.RepoResult("Claude Code harness", Path("/tmp/x"), detail="already up to date"),
        hw.RepoResult("smart-agents", Path("/tmp/y"), detail="already up to date"),
        hw.RepoResult("Codex harness", Path("/tmp/z"), detail="already up to date"),
        hw.RepoResult("Team Nebula skills", Path("/tmp/s"), detail="already up to date"),
    ],
    routing_ok=True,
    grok_ok=True,
)
msg = hw.compose_message(report)
check("all-good message is short", msg == "Weekly harness check: all good. Nothing needs you.")
check("all-good stays under the text cap", len(msg) <= hw.MAX_NOTIFY_CHARS)

# 7. leftovers and missing keys, no paths, ids, or links
report = hw.Report(
    repos=[
        hw.RepoResult("Claude Code harness", Path("/Users/screddy/projects/SRC/claude-code-harness"), detail="already up to date"),
        hw.RepoResult("smart-agents", Path("/Users/screddy/projects/SRC/smart-agents"), detail="already up to date"),
        hw.RepoResult("Codex harness", Path("/Users/screddy/projects/SRC/codex-harness"), detail="already up to date"),
        hw.RepoResult("Team Nebula skills", Path("/Users/screddy/projects/TMN/tmn-skills"), detail="already up to date"),
    ],
    extras=[
        hw.RepoResult(
            "older Team Nebula skills checkout",
            Path("/Users/screddy/TeamNebula/teamnebula/repos/tmn-skills-main"),
            dirty=True,
            stale=True,
            behind=201,
            dirty_names=["pager-skill"],
        ),
        hw.RepoResult(
            "other Team Nebula skills checkout",
            Path("/Users/screddy/TeamNebula/teamnebula/repos/tmn-skills"),
            detached=True,
            stale=True,
            behind=102,
        ),
    ],
    routing_ok=True,
    grok_ok=True,
    draft_titles=[
        "feat: corpus_judge MCP tool for JEV lesson applicability",
        "Add the official Team Nebula banner to tmn-design",
        "Align tmn-design with the website's rounded shape language",
    ],
    missing_keys=["API_TOKEN"],
)
msg = hw.compose_message(report)
check("sample message covers the check", "Claude Code harness" in msg and "smart-agents" in msg)
check("sample message notes drafts without numbers", "3 draft" in msg or "three draft" in msg or "draft pull request" in msg)
check("sample message has no file paths", "/Users/" not in msg and "tmn-skills-main" not in msg and "projects/" not in msg)
check("sample message has no ticket keys or PR numbers", "SCR-" not in msg and "#" not in msg and "http" not in msg)
check("sample message names the missing key only as Hostinger context or API token", "API_TOKEN" not in msg and "Hostinger" in msg)
check("sample message mentions unsaved pager edits", "pager-skill" in msg or "pager" in msg)
check("sample message asks Shawn what to do with the edits", "kept" in msg or "dropped" in msg or "tell me" in msg)
check("sample message stays under the text cap", len(msg) <= hw.MAX_NOTIFY_CHARS, f"len={len(msg)} text={msg}")
check("redact hides a notify URL token", "<redacted>" in hw.redact("POST http://127.0.0.1:4319/bluebubbles/supersecrettokenvalue/notify"))

# 7b. nothing pulled, but something still needs Shawn: count matches UPDATE_REPOS
report = hw.Report(
    repos=[
        hw.RepoResult("Claude Code harness", Path("/tmp/x"), detail="already up to date"),
        hw.RepoResult("smart-agents", Path("/tmp/y"), detail="already up to date"),
        hw.RepoResult("Codex harness", Path("/tmp/z"), detail="already up to date"),
    ],
    routing_ok=True,
    grok_ok=True,
    missing_keys=["API_TOKEN"],
)
msg = hw.compose_message(report)
check("unpulled summary counts the current update repos", "All three already matched" in msg, msg)
check("unpulled summary does not say four", "All four" not in msg, msg)
check("unpulled summary stays under the text cap", len(msg) <= hw.MAX_NOTIFY_CHARS, f"len={len(msg)} text={msg}")

# 8. message cap trims on a space
long_needs = ["x" * 200, "y" * 200, "z" * 200]
report = hw.Report(repos=[], routing_ok=True, grok_ok=True, missing_keys=[], draft_titles=long_needs)
# force long needs via missing keys that get joined
report = hw.Report(
    repos=[hw.RepoResult("Claude Code harness", Path("a"))],
    routing_ok=True,
    grok_ok=True,
    missing_keys=["THIS_IS_A_VERY_LONG_ENV_KEY_NAME_THAT_SHOULD_BE_LISTED_" + "A" * 80,
                  "ANOTHER_VERY_LONG_ENV_KEY_NAME_" + "B" * 80,
                  "THIRD_VERY_LONG_ENV_KEY_NAME_" + "C" * 80],
)
msg = hw.compose_message(report)
check("overlong message is trimmed to the cap", len(msg) <= hw.MAX_NOTIFY_CHARS)

if failures:
    print(f"\n{len(failures)} failed")
    sys.exit(1)
print("\nall tests passed")
