#!/usr/bin/env python3
"""Install Shawn's machine-level model routing for Claude Code, Codex, Cursor, Grok and Screddy IDE.

    python3 scripts/install-model-routing.py          # install or refresh (idempotent)
    python3 scripts/install-model-routing.py --check  # report what is missing; exit 1 if anything is
    python3 scripts/install-model-routing.py --home /tmp/h  # install into another home (tests, cloud)

It copies skills/model-routing to ~/.local/share/model-routing/skill, links that copy into each
tool's user skills folder, links ~/.local/bin/route-model, registers the Claude Code PreToolUse hook
in every Claude profile it finds, adds an always-on Cursor rule and a Codex AGENTS.md block.
Every file it edits is backed up first as <file>.bak-model-routing-<timestamp>. No credentials.
"""

import argparse
import json
import os
import shutil
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SKILL_SRC = REPO / "skills/model-routing"
STAMP = time.strftime("%Y%m%d-%H%M%S")
HOOK_CMD = ('f="$HOME/.local/share/model-routing/skill/scripts/route_model.py"; '
            '[ -f "$f" ] || exit 0; exec /usr/bin/env python3 "$f" hook-claude')
BEGIN, END = "<!-- model-routing:begin -->", "<!-- model-routing:end -->"
GUIDE = """## Model routing (delegated work)

Keep this session on its own model. Before you delegate a sub-task to another model or agent
(a subagent, a headless CLI run, a cloud agent, a Screddy IDE thread), run
`route-model route --host {host} --task "<the brief>"` and use the `model` it prints (plus `effort`
for Codex, `provider` for Screddy IDE). The pick comes from one JEV judgment, for best quality per
task, and is logged to ~/.local/state/model-routing/routing.jsonl. Prefer the one-step
`route-model run --host {host} --task "<the brief>"`: it walks a best-first ladder across providers,
so an out-of-credits, quota, rate-limit or auth failure moves the task to the next model instead of
failing. Devin is the top tier for hard, long-horizon engineering (JEV decides; `--escalate` forces it
after cheaper tiers failed). Read the `model-routing` skill for the ladders and the why."""


def backup(path):
    if path.exists() and not path.is_symlink():
        shutil.copy2(path, path.with_name(f"{path.name}.bak-model-routing-{STAMP}"))


def link(target, link_path, report):
    link_path.parent.mkdir(parents=True, exist_ok=True)
    if link_path.is_symlink() and Path(os.readlink(link_path)) == target:
        return
    if link_path.exists() and not link_path.is_symlink():
        report.append(f"skip {link_path}: a real file or folder is there")
        return
    if link_path.is_symlink():
        link_path.unlink()
    link_path.symlink_to(target)
    report.append(f"linked {link_path}")


def claude_profiles(home):
    found = [home / ".claude"]
    config_dir = os.environ.get("CLAUDE_CONFIG_DIR") if home == Path.home() else None
    if config_dir and Path(config_dir).expanduser() != home / ".claude":
        found.append(Path(config_dir).expanduser())
    team = home / "TeamNebula/team-context"
    if team.is_dir() and team not in found:
        found.append(team)
    return [p for p in found if p.is_dir()]


def hook_present(settings):
    for group in settings.get("hooks", {}).get("PreToolUse", []):
        for hook in group.get("hooks", []):
            if "model-routing" in hook.get("command", "") and "hook-claude" in hook.get("command", ""):
                return True
    return False


def register_hook(profile, report, check):
    path = profile / "settings.json"
    settings = json.loads(path.read_text()) if path.exists() else {}
    if hook_present(settings):
        return True
    if check:
        report.append(f"missing Claude hook in {path}")
        return False
    backup(path)
    settings.setdefault("hooks", {}).setdefault("PreToolUse", []).append(
        {"matcher": "Agent|Task", "hooks": [{"type": "command", "command": HOOK_CMD, "timeout": 60}]})
    path.write_text(json.dumps(settings, indent=2) + "\n")
    report.append(f"registered Claude hook in {path}")
    return True


def write_block(path, host, report, check):
    text = path.read_text() if path.exists() else ""
    block = f"{BEGIN}\n{GUIDE.format(host=host)}\n{END}"
    if block in text:
        return True
    if check:
        report.append(f"missing routing block in {path}")
        return False
    backup(path)
    if BEGIN in text and END in text:
        start, end = text.index(BEGIN), text.index(END) + len(END)
        text = text[:start] + block + text[end:]
    else:
        text = text.rstrip("\n") + ("\n\n" if text else "") + block + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    report.append(f"wrote routing block in {path}")
    return True


def write_cursor_rule(home, report, check):
    path = home / ".cursor/rules/model-routing.mdc"
    body = ("---\ndescription: Route delegated sub-tasks to the best model for the task.\n"
            "alwaysApply: true\n---\n\n" + GUIDE.format(host="cursor") +
            "\n\nOn Cursor use only Shawn's personal account: `cursor-agent-personal` for the CLI, "
            "the personal account for Cloud Agents. Never switch or use the Team Nebula login.\n")
    if path.exists() and path.read_text() == body:
        return True
    if check:
        report.append(f"missing or stale {path}")
        return False
    backup(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body)
    report.append(f"wrote {path}")
    return True


def provision_devin(home, report, check):
    """Expose the Devin CLI Screddy's IDE installed as ~/.local/bin/devin, so routing can reach it."""
    link_path = home / ".local/bin/devin"
    on_path = shutil.which("devin") if home == Path.home() else None
    if link_path.exists() or (on_path and Path(on_path) != link_path):
        return
    builds = sorted(home.glob(".screddys-ide/tools/devin/*/*/bin/devin"),
                    key=lambda p: [int(x) if x.isdigit() else 0 for x in p.parts[-4].split(".")])
    if not builds:
        report.append("note: no Devin CLI on this machine; Devin rungs will be skipped at runtime")
        return
    if check:
        report.append(f"note: Devin CLI not linked yet ({builds[-1]})")
        return
    link(builds[-1], link_path, report)


def install(home, check):
    report, ok = [], True
    dest = home / ".local/share/model-routing/skill"
    if check:
        same = dest.is_dir() and all((dest / f).read_bytes() == (SKILL_SRC / f).read_bytes()
                                     for f in ("SKILL.md", "routing.json", "scripts/route_model.py"))
        if not same:
            report.append(f"stale or missing {dest}")
            ok = False
    else:
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(SKILL_SRC, dest, ignore=shutil.ignore_patterns("__pycache__", "tests"))
        (dest / "scripts/route_model.py").chmod(0o755)
        report.append(f"copied skill to {dest}")
    skill_dirs = [home / ".claude/skills", home / ".agents/skills", home / ".codex/skills",
                  home / ".cursor/skills", home / ".grok/skills"]
    for profile in claude_profiles(home):
        skills = profile / "skills"
        if skills.exists() and skills.resolve() not in [d.resolve() for d in skill_dirs if d.exists()]:
            skill_dirs.append(skills.resolve())
    for folder in skill_dirs:
        if not folder.exists() and folder != home / ".claude/skills":
            continue
        target = folder / "model-routing"
        if check:
            if not (target.is_symlink() and Path(os.readlink(target)) == dest):
                report.append(f"missing link {target}")
                ok = False
        else:
            link(dest, target, report)
    bin_link = home / ".local/bin/route-model"
    if check:
        ok &= bin_link.is_symlink()
    else:
        link(dest / "scripts/route_model.py", bin_link, report)
    provision_devin(home, report, check)
    for profile in claude_profiles(home):
        ok &= register_hook(profile, report, check)
    ok &= write_cursor_rule(home, report, check)
    ok &= write_block(home / ".codex/AGENTS.md", "codex", report, check)
    return ok, report


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--home", default=str(Path.home()))
    args = parser.parse_args()
    ok, report = install(Path(args.home).expanduser(), args.check)
    for line in report:
        print(line)
    print("model routing: " + ("installed" if ok else "incomplete"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
