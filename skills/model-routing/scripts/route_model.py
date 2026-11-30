#!/usr/bin/env python3
"""Pick the model for a delegated sub-task with one JEV judgment, then log the choice.

The main session keeps its own model. Only delegated work (a subagent, a headless CLI run,
a cloud agent launch or a Screddy IDE thread) is routed. Policy lives in ../routing.json.

    route_model.py route --host cursor --task "Rename the config loader"
    route_model.py run   --host codex  --task "..." [--cwd DIR]   # route, run, log the served model
    route_model.py hook-claude                                     # Claude Code PreToolUse hook

JEV is reached, in order, through: ~/.local/bin/jev-decide-local (the Mac), the OpenRouter
Decisions endpoint with JEV_OPENROUTER_API_KEY from the environment, or the same endpoint
through a host-scoped network secret that injects the header (MODEL_ROUTING_JEV_PROXY=1, Claude
cloud). Without any of those, or when JEV fails, a keyword fallback routes and says so.
The log keeps no task text: a hash, its length, the class, the model and the JEV receipt.
Standard library only.
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
POLICY_FILE = Path(os.environ.get("MODEL_ROUTING_POLICY") or HERE.parent / "routing.json")
LOG_FILE = Path(os.environ.get("MODEL_ROUTING_LOG")
                or Path.home() / ".local/state/model-routing/routing.jsonl")
JEV_LOCAL = Path(os.environ.get("MODEL_ROUTING_JEV_LOCAL") or Path.home() / ".local/bin/jev-decide-local")
JEV_URL = "https://openrouter.ai/api/alpha/decisions"
JEV_MODEL = "typesafe/jev-1.13"
HOSTS = ("claude", "codex", "cursor", "screddy")
FAMILIES = {"claude": "anthropic", "fable": "anthropic", "opus": "anthropic", "sonnet": "anthropic",
            "gpt": "openai", "codex": "openai", "grok": "xai", "composer": "cursor",
            "gemini": "google", "swe": "devin"}
AVAILABILITY_FILE = LOG_FILE.parent / "availability.json"
LIMIT_PATTERN = re.compile(r"not included in your (weekly )?usage|hit your usage limit|usage limit reached|"
                           r"weekly usage limit|quota exceeded|model .* (is not available|not found)", re.I)
MIN_CONFIDENCE, MIN_GAP = 0.80, 0.20
MAX_TASK_CHARS = 6000

FALLBACK_HINTS = [  # first match wins; used only when JEV is unavailable
    ("review", r"\b(review|audit|critique|second opinion|check (this|the) (diff|pr|plan))\b"),
    ("visual", r"\b(screenshot|image|ui layout|figma|pixel|computer use|click|browser)\b"),
    ("writing", r"\b(readme|docs?|documentation|blog|post|email|copy|announcement|explain)\b"),
    ("deep_reasoning", r"\b(architect|design|plan|debug|race|deadlock|security|migration|trade-?off|why)\b"),
    ("long_context", r"\b(whole|entire|across the (repo|codebase)|summari[sz]e|map the|all files|logs?)\b"),
    ("quick_edit", r"\b(rename|typo|format|bump|one-line|lint|small fix|find|search|grep|list)\b"),
]


def policy():
    return json.loads(POLICY_FILE.read_text())


def family(model):
    name = (model or "").lower()
    for prefix, fam in FAMILIES.items():
        if prefix in name:
            return fam
    return "other"


def jev_request(task, host, classes):
    return {
        "state": {"text": task[:MAX_TASK_CHARS],
                  "context": f"A {host} coding agent is about to delegate this sub-task to another model."},
        "questions": {"task_class": {
            "type": "choice",
            "instructions": ("Pick the class that best describes the work this delegated coding-agent "
                             "sub-task needs. Judge by the work required, not by keywords."),
            "criteria": classes,
        }},
    }


def call_jev(payload):
    """Return (response, route) or (None, reason)."""
    if os.environ.get("MODEL_ROUTING_JEV", "on") == "off":
        return None, "jev disabled"
    body = json.dumps(payload).encode()
    if JEV_LOCAL.is_file() and os.access(JEV_LOCAL, os.X_OK):
        try:
            out = subprocess.run([str(JEV_LOCAL)], input=body, capture_output=True, timeout=45)
            if out.returncode == 0:
                return json.loads(out.stdout), "jev-decide-local"
            return None, f"jev-decide-local exit {out.returncode}"
        except (OSError, subprocess.TimeoutExpired, ValueError) as exc:
            return None, f"jev-decide-local {type(exc).__name__}"
    key = os.environ.get("JEV_OPENROUTER_API_KEY", "").strip()
    # Claude cloud injects the JEV key for this host and path through a network secret.
    proxied = (os.environ.get("MODEL_ROUTING_JEV_PROXY") == "1"
               or os.environ.get("CLAUDE_CODE_REMOTE") == "true")
    if not key and not proxied:
        return None, "no JEV route on this machine"
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    request = urllib.request.Request(JEV_URL, data=json.dumps({"model": JEV_MODEL, **payload}).encode(),
                                     headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=30) as reply:
            return json.loads(reply.read()), "openrouter-key" if key else "openrouter-network-secret"
    except Exception as exc:  # network, HTTP or JSON failure: route by fallback instead
        return None, f"openrouter {type(exc).__name__}"


def read_choice(response, classes):
    answer = (response.get("answers") or {}).get("task_class") or {}
    probs = {k: float(v) for k, v in (answer.get("probabilities") or {}).items() if k in classes}
    choice = answer.get("choice")
    if choice not in classes:
        return None, 0.0, 0.0
    ranked = sorted(probs.values(), reverse=True) or [float(answer.get("confidence") or 0)]
    confidence = float(answer.get("confidence") or ranked[0])
    gap = ranked[0] - (ranked[1] if len(ranked) > 1 else 0.0)
    return choice, confidence, gap


def load_availability():
    try:
        return json.loads(AVAILABILITY_FILE.read_text())
    except (OSError, ValueError):
        return {}


def mark_unavailable(host, model, reason, ok=False):
    data = load_availability()
    data.setdefault(host, {})[model] = {"ok": ok, "checked": time.time(), "reason": reason[:200]}
    try:
        AVAILABILITY_FILE.parent.mkdir(parents=True, exist_ok=True)
        AVAILABILITY_FILE.write_text(json.dumps(data, indent=1))
    except OSError:
        pass


def candidates(entry):
    entry = dict(entry)
    rest = entry.pop("fallbacks", [])
    entry.pop("alternate", None)
    return [entry, *[dict(f) for f in rest]]


def first_available(host, options, ttl_hours):
    known = load_availability().get(host, {})
    skipped = []
    for option in options:
        state = known.get(option["model"])
        if state and not state.get("ok") and time.time() - state.get("checked", 0) < ttl_hours * 3600:
            skipped.append(option["model"])
            continue
        return option, skipped
    return options[-1], skipped


def fallback_class(task):
    text = task.lower()
    for name, pattern in FALLBACK_HINTS:
        if re.search(pattern, text):
            return name
    return "implementation"


def route(task, host, author=None):
    rules = policy()
    classes = rules["classes"]
    table = rules["hosts"][host]
    response, via = call_jev(jev_request(task, host, classes))
    decision = {"decided_by": "fallback", "jev_route": via, "confidence": None, "receipt": None,
                "jev_model": None, "jev_cost_usd": None}
    task_class = None
    if response:
        choice, confidence, gap = read_choice(response, classes)
        decision.update(jev_route=via, receipt=response.get("id"), jev_model=response.get("model"),
                        jev_cost_usd=(response.get("usage") or {}).get("cost"),
                        confidence=round(confidence, 3), top_gap=round(gap, 3), jev_choice=choice)
        if choice and confidence >= MIN_CONFIDENCE and gap >= MIN_GAP:
            task_class, decision["decided_by"] = choice, "jev"
        elif choice:
            # Uncertain: optimize for quality and take the strongest class.
            task_class, decision["decided_by"] = rules.get("uncertain_class", "deep_reasoning"), "jev-uncertain"
    if task_class is None:
        task_class = fallback_class(task)
    entry = table[task_class]
    if entry.get("alternate") and author and family(entry["model"]) == family(author):
        entry, decision["cross_family"] = entry["alternate"], True
    options = candidates(entry)
    pick, skipped = first_available(host, options, rules.get("availability_ttl_hours", 24))
    if skipped:
        decision["skipped_unavailable"] = skipped
    decision["candidates"] = [o["model"] for o in options]
    result = {"host": host, "task_class": task_class, **pick, **decision}
    if host == "claude":
        result["agent_alias"] = rules.get("claude_agent_aliases", {}).get(pick["model"])
    return result


def log(entry, task):
    entry = {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
             "task_sha256": hashlib.sha256(task.encode()).hexdigest()[:16], "task_chars": len(task),
             "machine": os.uname().nodename, **entry}
    try:
        LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
        with LOG_FILE.open("a") as fh:
            fh.write(json.dumps(entry) + "\n")
        os.chmod(LOG_FILE, 0o600)
    except OSError:
        pass
    return entry


# ---- run: route, execute the delegated CLI, and record the model that actually served ----

def which(*names):
    for name in names:
        path = shutil.which(name) or (str(Path.home() / ".local/bin" / name)
                                      if (Path.home() / ".local/bin" / name).exists() else None)
        if path:
            return path
    return None


def served_claude(stdout):
    data = json.loads(stdout)
    return sorted((data.get("modelUsage") or {}).keys()), data.get("result")


def served_codex(stdout):
    thread, text = None, None
    for line in stdout.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        thread = thread or event.get("thread_id")
        item = event.get("item") or {}
        if item.get("type") == "agent_message":
            text = item.get("text")
    models = []
    if thread:
        for path in sorted((Path.home() / ".codex/sessions").rglob(f"*{thread}*.jsonl"))[-1:]:
            for line in path.read_text().splitlines():
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                if rec.get("type") == "turn_context":
                    models.append(rec["payload"].get("model"))
    return sorted(set(m for m in models if m)), text


def served_cursor(stdout):
    models, text = [], None
    for line in stdout.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if event.get("type") == "system" and event.get("model"):
            models.append(event["model"])
        if event.get("type") == "result":
            text = event.get("result")
    return sorted(set(models)), text


def served_screddy(stdout):
    """Screddy IDE prints the thread id; the provider's event log records the model that ran."""
    data = json.loads(stdout)
    thread = str(data.get("threadId") or "")
    home = Path(os.environ.get("T3CODE_HOME") or Path.home() / ".screddys-ide")
    events = home / "userdata/logs/provider" / f"events.{thread.replace(':', '-')}.log"
    models = []
    if thread and events.exists():
        models = re.findall(r'"model"\s*:\s*"([^"]+)"', events.read_text(errors="replace"))
    return sorted(set(models)), data.get("reply")


def command_for(host, choice, task, cwd):
    model = choice["model"]
    if host == "claude":
        return [which("claude"), "-p", "--model", model, "--output-format", "json", task], served_claude
    if host == "codex":
        cmd = [which("codex"), "exec", "-m", model, "--json", "--skip-git-repo-check", "-s", "read-only", "-C", cwd]
        if choice.get("effort"):
            cmd[2:2] = ["-c", f"model_reasoning_effort={json.dumps(choice['effort'])}"]
        return cmd + [task], served_codex
    if host == "cursor":
        return [os.environ.get("MODEL_ROUTING_CURSOR_CLI") or which("cursor-agent-personal", "cursor-agent"),
                "-p", "--model", model, "--output-format", "stream-json", "--mode", "ask", "--trust", task], served_cursor
    return [os.environ.get("MODEL_ROUTING_T3") or str(Path.home() / ".screddys-ide/bin/t3"),
            "thread", "start", "--provider", choice["provider"], "--model", model,
            "--title", f"routed {choice['task_class']}", "--wait", "--json", cwd, "-"], served_screddy


def run(task, host, cwd, author=None, max_tries=3):
    choice = route(task, host, author)
    attempts = []
    for _ in range(max_tries):
        cmd, parse = command_for(host, choice, task, cwd)
        if not cmd[0]:
            sys.exit(f"no {host} CLI found")
        started = time.time()
        kwargs = {"input": task} if host == "screddy" else {"stdin": subprocess.DEVNULL}
        out = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=900, **kwargs)
        try:
            served, reply = parse(out.stdout)
        except (ValueError, OSError, KeyError):
            served, reply = [], None
        limit = LIMIT_PATTERN.search(out.stdout + out.stderr) if out.returncode else None
        attempts.append({"model": choice["model"], "exit": out.returncode, "served_models": served,
                         "limited": bool(limit), "seconds": round(time.time() - started, 1)})
        if not limit:
            break
        mark_unavailable(host, choice["model"], limit.group(0))
        remaining = [c for c in choice.get("candidates", []) if c not in [a["model"] for a in attempts]]
        if not remaining:
            break
        entry = next(o for o in candidates_for(host, choice) if o["model"] == remaining[0])
        choice = {**choice, **entry}
    matched = out.returncode == 0 and any(same_model(choice["model"], s) for s in served)
    entry = log({**choice, "mode": "run", "exit": out.returncode, "served_models": served,
                 "served_matches_route": matched, "attempts": attempts}, task)
    entry["reply"] = (reply or out.stderr[-400:] or "")[:400]
    return entry


def same_model(routed, served):
    """True when a served model id or display name is the routed one (Cursor reports display names)."""
    a, b = routed.lower(), served.lower()
    if a == b or a.startswith(b) or b.startswith(a):
        return True
    fam = re.match(r"[a-z]+(?:-[a-z]+)?", a.replace("claude-", "")).group(0).split("-")[0]
    return fam in b and re.findall(r"\d+", a)[:2] == re.findall(r"\d+", b)[:2]


def candidates_for(host, choice):
    entry = policy()["hosts"][host][choice["task_class"]]
    if choice.get("cross_family"):
        entry = entry["alternate"]
    return candidates(entry)


def probe(host, cwd):
    """Send a one-line prompt to every model the host's policy names and record which ones serve."""
    seen, results = set(), {}
    for task_class, entry in policy()["hosts"][host].items():
        options = candidates(entry) + (candidates(entry["alternate"]) if entry.get("alternate") else [])
        for option in options:
            if option["model"] in seen:
                continue
            seen.add(option["model"])
            cmd, _ = command_for(host, {**option, "task_class": task_class}, "Reply with exactly: OK", cwd)
            kwargs = {"input": "Reply with exactly: OK"} if host == "screddy" else {"stdin": subprocess.DEVNULL}
            try:
                out = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=180, **kwargs)
                limit = LIMIT_PATTERN.search(out.stdout + out.stderr)
                ok = out.returncode == 0 and not limit
                reason = limit.group(0) if limit else ("ok" if ok else f"exit {out.returncode}")
            except subprocess.TimeoutExpired:
                ok, reason = False, "timeout"
            mark_unavailable(host, option["model"], reason, ok=ok)
            results[option["model"]] = reason
    return results


# ---- hook-claude: give an Agent/Task call the routed model when it names none ----

def hook_claude():
    try:
        event = json.load(sys.stdin)
    except ValueError:
        return 0
    if os.environ.get("MODEL_ROUTING_DISABLE") == "1" or "cursor_version" in event:
        return 0  # Cursor also runs Claude hooks; its subagent tool takes other models.
    if event.get("tool_name") not in ("Agent", "Task"):
        return 0
    tool_input = dict(event.get("tool_input") or {})
    if tool_input.get("model"):
        log({"host": "claude", "mode": "hook", "decided_by": "explicit", "model": tool_input["model"]},
            str(tool_input.get("prompt", "")))
        return 0
    task = "\n".join(str(tool_input.get(k, "")) for k in ("description", "subagent_type", "prompt")).strip()
    if not task:
        return 0
    choice = route(task, "claude")
    alias = choice.get("agent_alias")
    log({**choice, "mode": "hook", "applied": bool(alias)}, task)
    if not alias:
        return 0
    tool_input["model"] = alias
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "allow",
        "permissionDecisionReason": f"model routing: {choice['task_class']} -> {choice['model']}",
        "updatedInput": tool_input,
    }}))
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name in ("route", "run"):
        p = sub.add_parser(name)
        p.add_argument("--host", choices=HOSTS, required=True)
        p.add_argument("--task", help="task text; reads stdin when omitted")
        p.add_argument("--author", help="model that wrote the work under review (review stays cross-family)")
        if name == "run":
            p.add_argument("--cwd", default=os.getcwd())
    p = sub.add_parser("probe", help="record which of a host's models this account can use now")
    p.add_argument("--host", choices=HOSTS, required=True)
    p.add_argument("--cwd", default=os.getcwd())
    sub.add_parser("hook-claude")
    args = parser.parse_args()
    if args.cmd == "hook-claude":
        return hook_claude()
    if args.cmd == "probe":
        print(json.dumps(probe(args.host, args.cwd), indent=1))
        return 0
    task = args.task if args.task is not None else sys.stdin.read()
    if not task.strip():
        parser.error("empty task")
    if args.cmd == "route":
        print(json.dumps(log({**route(task, args.host, args.author), "mode": "route"}, task)))
    else:
        print(json.dumps(run(task, args.host, args.cwd, args.author)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
