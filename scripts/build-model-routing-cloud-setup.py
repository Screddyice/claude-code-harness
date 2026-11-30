#!/usr/bin/env python3
"""Print a cloud environment setup script that installs Shawn's model routing for the session user.

A cloud session starts on a fresh machine and cannot read this private repo, so the script carries
the skill files inside it. Paste the output (or append it) into the Claude Code cloud environment's
setup script, or a Cursor Cloud environment's install step. Build it fresh; it is not checked in.

    python3 scripts/build-model-routing-cloud-setup.py > model-routing-cloud-setup.sh

JEV in Claude cloud goes through the environment's network secret for
openrouter.ai/api/alpha/decisions (the router detects CLAUDE_CODE_REMOTE). Elsewhere, without a
JEV route, the router uses its keyword fallback and logs that it did.
"""

from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SKILL = REPO / "skills/model-routing"
FILES = ["SKILL.md", "routing.json", "scripts/route_model.py"]

HEAD = """# ---- model routing (Screddyice/claude-code-harness, generated; rebuild, don't edit) ----
mr_dest="$HOME/.local/share/model-routing/skill"
mkdir -p "$mr_dest/scripts" "$HOME/.local/bin"
"""

TAIL = r"""
chmod 755 "$mr_dest/scripts/route_model.py"
ln -sfn "$mr_dest/scripts/route_model.py" "$HOME/.local/bin/route-model"
for d in "$HOME/.claude/skills" "$HOME/.agents/skills" "$HOME/.cursor/skills"; do
  mkdir -p "$d" && ln -sfn "$mr_dest" "$d/model-routing"
done
python3 - <<'MR_PY'
import json, os
from pathlib import Path
cmd = ('f="$HOME/.local/share/model-routing/skill/scripts/route_model.py"; '
       '[ -f "$f" ] || exit 0; exec /usr/bin/env python3 "$f" hook-claude')
for profile in {Path.home() / ".claude", Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")}:
    profile.mkdir(parents=True, exist_ok=True)
    path = profile / "settings.json"
    settings = json.loads(path.read_text()) if path.exists() else {}
    groups = settings.setdefault("hooks", {}).setdefault("PreToolUse", [])
    if not any("hook-claude" in h.get("command", "") for g in groups for h in g.get("hooks", [])):
        groups.append({"matcher": "Agent|Task", "hooks": [{"type": "command", "command": cmd, "timeout": 60}]})
        path.write_text(json.dumps(settings, indent=2) + "\n")
MR_PY
echo "model routing: installed for $(id -un) (route-model, Claude Agent hook, skill)"
# ---- end model routing ----
"""


def main():
    parts = [HEAD]
    for name in FILES:
        text = (SKILL / name).read_text()
        assert "MR_FILE_EOF" not in text
        parts.append(f"cat > \"$mr_dest/{name}\" <<'MR_FILE_EOF'\n{text.rstrip(chr(10))}\nMR_FILE_EOF\n")
    parts.append(TAIL)
    print("".join(parts), end="")


if __name__ == "__main__":
    main()
