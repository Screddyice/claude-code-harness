#!/usr/bin/env python3
"""Offline tests for skills/model-routing and scripts/install-model-routing.py (no JEV calls)."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
ROUTER = REPO / "skills/model-routing/scripts/route_model.py"
INSTALL = REPO / "scripts/install-model-routing.py"
failures = []


def check(name, cond):
    print(("  ok   " if cond else "  FAIL ") + name)
    if not cond:
        failures.append(name)


def router(args, env, stdin=None):
    out = subprocess.run([sys.executable, str(ROUTER), *args], input=stdin, capture_output=True,
                         text=True, env=env, timeout=30)
    return out


with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    log = tmp / "routing.jsonl"
    base = {**os.environ, "MODEL_ROUTING_LOG": str(log), "MODEL_ROUTING_JEV_LOCAL": str(tmp / "none"),
            "JEV_OPENROUTER_API_KEY": "", "MODEL_ROUTING_JEV_PROXY": ""}

    # 1. No JEV route: keyword fallback, logged without task text.
    env = {**base, "MODEL_ROUTING_JEV": "off"}
    secret_task = "Rename the helper SECRET-TASK-TEXT in utils.py"
    out = json.loads(router(["route", "--host", "cursor", "--task", secret_task], env).stdout)
    check("fallback routes a rename to quick_edit", out["task_class"] == "quick_edit")
    check("fallback cursor quick_edit model", out["model"] == "composer-2.5")
    check("fallback is labelled", out["decided_by"] == "fallback")
    check("log has no task text", "SECRET-TASK-TEXT" not in log.read_text())

    # 2. Fake JEV: confident answer is used; uncertain answer takes deep_reasoning.
    fake = tmp / "jev"
    def fake_jev(choice, probs):
        fake.write_text("#!/bin/sh\ncat >/dev/null\necho '" + json.dumps({
            "id": "gen-dec-test", "model": "typesafe/jev-test", "usage": {"cost": 0.00001},
            "answers": {"task_class": {"type": "choice", "choice": choice, "probabilities": probs}}}) + "'\n")
        fake.chmod(0o755)
    env = {**base, "MODEL_ROUTING_JEV_LOCAL": str(fake)}
    fake_jev("review", {"review": 0.93, "implementation": 0.07})
    out = json.loads(router(["route", "--host", "codex", "--task", "look at this"], env).stdout)
    check("confident JEV choice is used", out["task_class"] == "review" and out["decided_by"] == "jev")
    check("receipt kept", out["receipt"] == "gen-dec-test")
    out = json.loads(router(["route", "--host", "cursor", "--task", "x", "--author", "claude-opus-5-5"], env).stdout)
    check("review of Claude work leaves the Claude family on Cursor", out["model"] == "gpt-5.6-sol-xhigh")
    fake_jev("implementation", {"implementation": 0.55, "quick_edit": 0.45})
    out = json.loads(router(["route", "--host", "claude", "--task", "x"], env).stdout)
    check("uncertain JEV takes the strongest class", out["task_class"] == "deep_reasoning"
          and out["decided_by"] == "jev-uncertain")
    check("claude alias for fable", out["agent_alias"] == "fable")

    # 3. Claude hook: adds a model when none is set, keeps an explicit one, ignores Cursor.
    fake_jev("quick_edit", {"quick_edit": 0.95, "review": 0.05})
    event = {"tool_name": "Agent", "tool_input": {"description": "rename", "prompt": "Rename foo to bar"}}
    out = router(["hook-claude"], env, json.dumps(event))
    reply = json.loads(out.stdout)["hookSpecificOutput"]
    check("hook sets the routed alias", reply["updatedInput"]["model"] == "sonnet")
    check("hook keeps the prompt", reply["updatedInput"]["prompt"] == "Rename foo to bar")
    event["tool_input"]["model"] = "opus"
    check("hook leaves an explicit model", router(["hook-claude"], env, json.dumps(event)).stdout == "")
    check("hook ignores Cursor", router(["hook-claude"], env, json.dumps({**event, "cursor_version": "3"})).stdout == "")
    check("hook ignores other tools", router(["hook-claude"], env, json.dumps({"tool_name": "Bash"})).stdout == "")

    # 4. run: a usage-limit refusal marks the model unavailable and retries the next candidate.
    cli = tmp / "fake-cursor"
    cli.write_text("#!/bin/sh\n"
                   "for a in \"$@\"; do case $p in --model) m=$a;; esac; p=$a; done\n"
                   "if [ \"$m\" = claude-opus-5-5-high ]; then echo 'ActionRequiredError: Claude Opus 5.5 is not included in your weekly usage'; exit 1; fi\n"
                   "echo '{\"type\":\"system\",\"model\":\"GPT-5.6 Sol 1M Extra High\"}'\n"
                   "echo '{\"type\":\"result\",\"result\":\"ok\"}'\n")
    cli.chmod(0o755)
    fake_jev("review", {"review": 0.97, "writing": 0.03})
    out = json.loads(router(["run", "--host", "cursor", "--cwd", str(tmp), "--task", "review it"],
                            {**env, "MODEL_ROUTING_CURSOR_CLI": str(cli)}).stdout)
    check("limited model retried with the next candidate", out["model"] == "gpt-5.6-sol-xhigh" and out["exit"] == 0)
    check("served display name matches the routed slug", out["served_matches_route"] is True)
    out = json.loads(router(["route", "--host", "cursor", "--task", "review it"], env).stdout)
    check("route skips a model marked unavailable", out["model"] == "gpt-5.6-sol-xhigh"
          and out.get("skipped_unavailable") == ["claude-opus-5-5-high"])

    # 5. Installer: installs into a fresh home, is idempotent, and --check passes.
    home = tmp / "home"
    for d in (".claude", ".agents/skills", ".cursor/rules", ".codex"):
        (home / d).mkdir(parents=True)
    (home / ".claude/settings.json").write_text(json.dumps({"hooks": {"PreToolUse": []}, "model": "opus"}))
    (home / ".codex/AGENTS.md").write_text("# mine\n")
    run = lambda *a: subprocess.run([sys.executable, str(INSTALL), "--home", str(home), *a],
                                    capture_output=True, text=True)
    check("install succeeds", run().returncode == 0)
    check("second install succeeds", run().returncode == 0)
    check("check passes after install", run("--check").returncode == 0)
    settings = json.loads((home / ".claude/settings.json").read_text())
    hooks = [h for g in settings["hooks"]["PreToolUse"] for h in g["hooks"]]
    check("one Claude hook registered", sum("hook-claude" in h["command"] for h in hooks) == 1)
    check("other settings kept", settings["model"] == "opus")
    agents = (home / ".codex/AGENTS.md").read_text()
    check("Codex block added once, own text kept", agents.count("model-routing:begin") == 1 and "# mine" in agents)
    check("skill linked for Codex/Cursor", (home / ".agents/skills/model-routing/SKILL.md").exists())
    check("backups written", any(p.name.startswith("settings.json.bak-model-routing") for p in (home / ".claude").iterdir()))

print("model routing tests: " + ("all passed" if not failures else f"{len(failures)} failed"))
sys.exit(1 if failures else 0)
