#!/usr/bin/env python3
"""Register the PR challenge hook (scripts/hooks/push-challenge.sh) in one agent's hook file.

    register-push-challenge.py claude <settings.json>   # Claude Code profile (any CLAUDE_CONFIG_DIR)
    register-push-challenge.py codex  <hooks.json>      # ~/.codex/hooks.json
    register-push-challenge.py cursor <hooks.json>      # ~/.cursor/hooks.json

Copies the hook to ~/.local/lib/agent-harness/push-challenge.sh so every host runs one stable
path, then adds one entry. Other hooks are kept, a second run changes nothing, and an old
push-challenge entry pointing elsewhere is replaced.
"""
import json
import os
import shutil
import stat
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE / "hooks" / "push-challenge.sh"


def install_copy() -> Path:
    dest = Path.home() / ".local" / "lib" / "agent-harness" / "push-challenge.sh"
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(SOURCE, dest)
    dest.chmod(dest.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return dest


def is_ours(hook: dict) -> bool:
    return "push-challenge" in str(hook.get("command", ""))


def register(host: str, path: Path) -> None:
    dest = install_copy()
    cmd = f'bash "{dest}" {host}'
    data = json.loads(path.read_text()) if path.exists() and path.read_text().strip() else {}
    hooks = data.setdefault("hooks", {})
    if host == "cursor":
        data.setdefault("version", 1)
        entries = [h for h in hooks.get("beforeShellExecution", []) if not is_ours(h)]
        entries.append({"command": cmd, "timeout": 15})
        hooks["beforeShellExecution"] = entries
    else:
        groups = []
        for group in hooks.get("PreToolUse", []):
            kept = [h for h in group.get("hooks", []) if not is_ours(h)]
            if kept:
                groups.append({**group, "hooks": kept})
        groups.append({
            "matcher": "Bash" if host == "claude" else "^Bash$",
            "hooks": [{"type": "command", "command": cmd, "timeout": 15}],
        })
        hooks["PreToolUse"] = groups
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n")
    os.replace(tmp, path)
    print(f"push-challenge: registered for {host} in {path}")


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in ("claude", "codex", "cursor"):
        sys.exit(__doc__)
    register(sys.argv[1], Path(sys.argv[2]).expanduser())
