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
    def fake_jev(choice, probs, difficulty=2.0, long_horizon=0.05):
        fake.write_text("#!/bin/sh\ncat >/dev/null\necho '" + json.dumps({
            "id": "gen-dec-test", "model": "typesafe/jev-test", "usage": {"cost": 0.00001},
            "answers": {"task_class": {"type": "choice", "choice": choice, "probabilities": probs},
                        "difficulty": {"type": "score", "score": difficulty},
                        "execution": {"type": "choice",
                                      "choice": "long_horizon" if long_horizon >= 0.5 else "focused",
                                      "probabilities": {"long_horizon": long_horizon,
                                                        "focused": 1 - long_horizon}}}}) + "'\n")
        fake.chmod(0o755)
    env = {**base, "MODEL_ROUTING_JEV_LOCAL": str(fake)}
    fake_jev("review", {"review": 0.93, "implementation": 0.07})
    out = json.loads(router(["route", "--host", "codex", "--task", "look at this"], env).stdout)
    check("confident JEV choice is used", out["task_class"] == "review" and out["decided_by"] == "jev")
    check("receipt kept", out["receipt"] == "gen-dec-test")
    out = json.loads(router(["route", "--host", "cursor", "--task", "x", "--author", "claude-opus-5-5"], env).stdout)
    check("review of Claude work leaves the Claude family on Cursor", out["model"] == "gpt-5.6-sol-xhigh")
    check("cross-family ladder has no Claude rung",
          not any("claude" in r.split(":", 1)[1] for r in out["ladder"]))
    fake_jev("implementation", {"implementation": 0.55, "quick_edit": 0.45})
    out = json.loads(router(["route", "--host", "claude", "--task", "x"], env).stdout)
    check("uncertain JEV takes the strongest class", out["task_class"] == "deep_reasoning"
          and out["decided_by"] == "jev-uncertain")
    check("claude alias for fable", out["agent_alias"] == "fable")

    # 3. Devin escalation: only for hard, long-horizon engineering, or when forced.
    fake_jev("implementation", {"implementation": 0.95, "review": 0.05}, difficulty=3.6, long_horizon=0.97)
    out = json.loads(router(["route", "--host", "claude", "--task", "migrate everything"], env).stdout)
    check("hard long-horizon work goes to Devin Cloud", out["via"] == "devin" and out["model"] == "devin-cloud"
          and out["escalated"] == "jev")
    fake_jev("implementation", {"implementation": 0.95, "review": 0.05}, difficulty=3.6, long_horizon=0.1)
    out = json.loads(router(["route", "--host", "claude", "--task", "hard but focused"], env).stdout)
    check("hard but focused work stays on the host", out["via"] == "claude" and out["escalated"] is False)
    fake_jev("quick_edit", {"quick_edit": 0.95, "review": 0.05}, difficulty=3.9, long_horizon=0.99)
    out = json.loads(router(["route", "--host", "codex", "--task", "x", "--escalate"], env).stdout)
    check("quick edits never escalate to Devin", out["via"] == "codex")
    fake_jev("implementation", {"implementation": 0.95, "review": 0.05}, difficulty=1.0, long_horizon=0.0)
    out = json.loads(router(["route", "--host", "codex", "--task", "x", "--escalate"], env).stdout)
    check("--escalate puts Devin on top", out["model"] == "devin-cloud" and out["escalated"] == "forced")
    out = json.loads(router(["route", "--host", "claude", "--task", "x"], {**base, "MODEL_ROUTING_JEV": "off"}).stdout)
    check("keyword fallback never escalates", out["escalated"] is False)

    # 4. Every ladder crosses providers and ends with an always-available rung.
    sys.path.insert(0, str(ROUTER.parent))
    os.environ["MODEL_ROUTING_LOG"] = str(log)
    import route_model as rm
    rules = rm.policy()
    tail = [(e["via"], e["model"]) for e in rules["always_available"]]
    bad = []
    for host in rm.HOSTS:
        for cls in rules["classes"]:
            for esc in (False, True):
                rungs, _ = rm.ladder(rules, host, cls, escalate=esc)
                vias = {r["via"] for r in rungs}
                pairs = [(r["via"], r["model"]) for r in rungs]
                if pairs[-1] != tail[-1] or not set(tail) <= set(pairs) or len(vias) < 2:
                    bad.append(f"{host}/{cls}/{esc}")
                if any(not r.get("why") for r in rungs):
                    bad.append(f"{host}/{cls}: rung without why")
    check("every ladder ends with the always-available rungs and spans 2+ providers", not bad)
    samples = {
        "quota": ["You've hit your usage limit. Upgrade to Pro (https://chatgpt.com/codex/settings/usage) or try again at Dec 3rd, 2026 10:56 PM.",
                  "ActionRequiredError: Claude Opus 5.5 is not included in your weekly usage",
                  "Credit balance is too low", "Error: Upgrade to Pro to access this model (https://devin.ai/pricing)",
                  "insufficient_quota: You exceeded your current quota", "Claude AI usage limit reached|1764567890"],
        "rate_limit": ["429 Too Many Requests", "API Error: 529 Overloaded", "Rate limit exceeded, retry later"],
        "auth": ["Not logged in. Please run cursor-agent login", "Invalid API key · Please run /login",
                 "401 Unauthorized", "Error: authentication required. Run `devin auth login`"],
        "model_unavailable": ["The model gpt-9 does not exist or you do not have access to it",
                              "Cannot use this model: unknown"],
    }
    wrong = [f"{k}: {t}" for k, texts in samples.items() for t in texts if rm.classify_failure(t)[0] != k]
    check("runtime failures are classified for every provider", not wrong)
    check("a normal failure is not a limit", rm.classify_failure("TypeError: x is undefined")[0] is None)

    # 5. run: mid-run failures fall through the ladder until something serves.
    fakebin = tmp / "bin"
    fakebin.mkdir()
    behavior, calls = tmp / "behavior.json", tmp / "calls.txt"
    (fakebin / "fake-cli").write_text(r"""#!/usr/bin/env python3
import json, os, sys
via = os.path.basename(sys.argv[0]); args = sys.argv[1:]
model = next((args[i + 1] for i, a in enumerate(args[:-1]) if a in ("--model", "-m")), "devin-cloud")
if via == "t3":
    model = args[args.index("--model") + 1]
key = f"{via}:{model}"
open(os.environ["FAKE_CALLS"], "a").write(key + "\n")
mode = json.load(open(os.environ["FAKE_BEHAVIOR"])).get(key, "ok")
msgs = {"quota": {"codex": "You've hit your usage limit. Upgrade to Pro or try again at Dec 3rd, 2026 10:56 PM.",
                  "cursor-agent": "ActionRequiredError: GPT-5.3 Codex is not included in your weekly usage",
                  "claude": "Credit balance is too low", "devin": "Error: Upgrade to Pro to access this model (https://devin.ai/pricing)",
                  "t3": "provider error: usage limit reached"},
        "rate": "429 Too Many Requests", "auth": "Not logged in. Please run login first"}
if mode != "ok":
    text = msgs["quota"][via] if mode == "quota" else msgs[mode]
    if via == "codex":
        print(json.dumps({"type": "thread.started", "thread_id": "t-1"}))
        print(json.dumps({"type": "error", "message": text}))
        print(json.dumps({"type": "turn.failed", "error": {"message": text}})); sys.exit(1)
    if via == "claude" and mode == "rate":  # Claude reports some failures with exit 0 and is_error
        print(json.dumps({"is_error": True, "result": "API Error: " + text})); sys.exit(0)
    if via == "claude":
        print(json.dumps({"is_error": True, "result": text})); sys.exit(1)
    print(text, file=sys.stderr); sys.exit(1)
if via == "claude":
    print(json.dumps({"is_error": False, "result": "OK", "modelUsage": {model: {}}}))
elif via == "codex":
    print(json.dumps({"type": "thread.started", "thread_id": "t-1"}))
    print(json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": "OK"}}))
    print(json.dumps({"type": "turn.completed"}))
elif via == "cursor-agent":
    print(json.dumps({"type": "system", "model": model})); print(json.dumps({"type": "result", "result": "OK"}))
elif via == "t3":
    print(json.dumps({"threadId": "x", "status": "completed", "reply": "OK"}))
else:
    if "--export" in args:
        open(args[args.index("--export") + 1], "w").write(json.dumps({"model_name": model}))
    print("OK")
""")
    (fakebin / "fake-cli").chmod(0o755)
    for name in ("claude", "codex", "cursor-agent", "devin", "t3"):
        (fakebin / name).symlink_to(fakebin / "fake-cli")
    renv = {**env, "PATH": f"{fakebin}:{os.environ['PATH']}", "HOME": str(tmp / "runhome"),
            "MODEL_ROUTING_CURSOR_CLI": str(fakebin / "cursor-agent"), "MODEL_ROUTING_DEVIN_CLI": str(fakebin / "devin"),
            "MODEL_ROUTING_T3": str(fakebin / "t3"), "FAKE_CALLS": str(calls), "FAKE_BEHAVIOR": str(behavior)}
    avail = log.parent / "availability.json"
    def fresh(**modes):
        behavior.write_text(json.dumps(modes))
        calls.write_text("")
        avail.unlink(missing_ok=True)
    def run_task(host, *extra, task="do it"):
        out = router(["run", "--host", host, "--cwd", str(tmp), "--task", task, *extra], renv)
        return out, json.loads(out.stdout)
    def fallback_logs():
        return [json.loads(l) for l in log.read_text().splitlines() if '"mode": "fallback"' in l]

    fake_jev("implementation", {"implementation": 0.95, "review": 0.05})
    fresh(**{"codex:gpt-6.2-astra": "quota"})
    before = len(fallback_logs())
    proc, out = run_task("codex")
    check("Codex usage limit mid-run falls back to the next Codex model",
          proc.returncode == 0 and out["ok"] and out["model"] == "gpt-6.2-sol" and out["fallbacks"] == 1)
    check("the attempt records the quota failure", out["attempts"][0]["kind"] == "quota")
    check("each fallback is logged", len(fallback_logs()) == before + 1
          and fallback_logs()[-1]["from"] == "codex:gpt-6.2-astra" and fallback_logs()[-1]["to"] == "codex:gpt-6.2-sol")
    check("limited model marked unavailable", json.loads(avail.read_text())["codex"]["gpt-6.2-astra"]["ok"] is False)
    check("fallback is announced on stderr", "retrying on codex:gpt-6.2-sol" in proc.stderr)

    fresh(**{"cursor-agent:gpt-5.3-codex-high": "quota", "cursor-agent:claude-opus-5-5-high": "quota"})
    proc, out = run_task("cursor")
    check("Cursor 'not included in your weekly usage' walks to the included model",
          out["ok"] and out["model"] == "grok-4.7-high" and out["fallbacks"] == 2)
    check("served model matches the rung that ran", out["served_matches_route"] is True)

    fresh(**{"claude:claude-opus-5-5": "rate"})
    proc, out = run_task("claude")
    check("Claude is_error with exit 0 (rate limit) still falls back",
          out["ok"] and out["model"] == "claude-fable-5-2" and out["attempts"][0]["kind"] == "rate_limit")
    check("rate limits get a short TTL", json.loads(avail.read_text())["claude"]["claude-opus-5-5"]["kind"] == "rate_limit")

    fresh(**{"claude:claude-opus-5-5": "quota", "claude:claude-fable-5-2": "quota",
             "claude:claude-sonnet-5-5": "auth", "codex:gpt-6.2-astra": "quota",
             "cursor-agent:gpt-5.3-codex-high": "quota"})
    proc, out = run_task("claude")
    check("all of one provider out of credits moves to other providers",
          out["ok"] and out["via"] == "cursor" and out["model"] == "grok-4.7-high")
    check("auth failures fall back too", any(a["kind"] == "auth" for a in out["attempts"]))

    fresh(**{"t3:gpt-6.2-astra": "quota"})
    proc, out = run_task("screddy")
    check("Screddy IDE provider limit falls back", out["ok"] and out["model"] == "claude-opus-5-5"
          and out["via"] == "screddy")

    fake_jev("implementation", {"implementation": 0.95, "review": 0.05}, difficulty=3.7, long_horizon=0.95)
    fresh(**{"devin:devin-cloud": "quota", "devin:swe-2-1-max": "quota"})
    proc, out = run_task("claude")
    check("Devin tier out of credits falls back to the host's best model",
          out["ok"] and out["escalated"] == "jev" and out["via"] == "claude" and out["model"] == "claude-opus-5-5")
    fresh()
    proc, out = run_task("claude")
    check("Devin Cloud serves a hard long-horizon task", out["ok"] and out["model"] == "devin-cloud"
          and out["served_matches_route"])

    fake_jev("implementation", {"implementation": 0.95, "review": 0.05})
    everything = {f"{v}:{m}": "quota" for v, m in
                  [(r["via"].replace("cursor", "cursor-agent").replace("screddy", "t3"), r["model"])
                   for r in rm.ladder(rules, "codex", "implementation")[0]]}
    fresh(**everything)
    proc, out = run_task("codex")
    check("a task fails only when every rung failed", proc.returncode == 1 and out["exhausted"]
          and len(out["attempts"]) == len(rm.ladder(rules, "codex", "implementation")[0]))
    check("the last rung was the free Devin model", out["attempts"][-1]["model"] == "swe-2-flash-medium")

    fresh(**{"devin:swe-2-flash-medium": "ok"})
    proc, out = run_task("devin")
    check("--host devin starts at Devin Cloud", out["ok"] and out["model"] == "devin-cloud")

    # 6. Claude hook: adds a model when none is set, keeps an explicit one, ignores Cursor.
    fake_jev("quick_edit", {"quick_edit": 0.95, "review": 0.05})
    event = {"tool_name": "Agent", "tool_input": {"description": "rename", "prompt": "Rename foo to bar"}}
    out = router(["hook-claude"], env, json.dumps(event))
    reply = json.loads(out.stdout)["hookSpecificOutput"]
    check("hook sets the routed alias", reply["updatedInput"]["model"] == "sonnet")
    check("hook keeps the prompt", reply["updatedInput"]["prompt"] == "Rename foo to bar")
    fake_jev("implementation", {"implementation": 0.95, "review": 0.05}, difficulty=3.7, long_horizon=0.95)
    out = router(["hook-claude"], env, json.dumps(event))
    check("hook still picks a Claude model when Devin tops the ladder",
          json.loads(out.stdout)["hookSpecificOutput"]["updatedInput"]["model"] == "opus")
    event["tool_input"]["model"] = "opus"
    check("hook leaves an explicit model", router(["hook-claude"], env, json.dumps(event)).stdout == "")
    check("hook ignores Cursor", router(["hook-claude"], env, json.dumps({**event, "cursor_version": "3"})).stdout == "")
    check("hook ignores other tools", router(["hook-claude"], env, json.dumps({"tool_name": "Bash"})).stdout == "")

    # 7. Installer: installs into a fresh home, is idempotent, and --check passes.
    home = tmp / "home"
    for d in (".claude", ".agents/skills", ".cursor/rules", ".codex"):
        (home / d).mkdir(parents=True)
    (home / ".claude/settings.json").write_text(json.dumps({"hooks": {"PreToolUse": []}, "model": "opus"}))
    (home / ".codex/AGENTS.md").write_text("# mine\n")
    for build in ("3000.9.1", "3000.14.30821"):
        devin = home / f".screddys-ide/tools/devin/{build}/darwin-aarch64/bin/devin"
        devin.parent.mkdir(parents=True)
        devin.write_text("#!/bin/sh\n")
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
    check("Devin CLI provisioned from the newest Screddy build",
          os.readlink(home / ".local/bin/devin").endswith("3000.14.30821/darwin-aarch64/bin/devin"))
    check("backups written", any(p.name.startswith("settings.json.bak-model-routing") for p in (home / ".claude").iterdir()))

print("model routing tests: " + ("all passed" if not failures else f"{len(failures)} failed"))
sys.exit(1 if failures else 0)
