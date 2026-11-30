#!/usr/bin/env python3
"""Pick the model for a delegated sub-task with one JEV judgment, then log the choice.

The main session keeps its own model. Only delegated work (a subagent, a headless CLI run,
a cloud agent launch or a Screddy IDE thread) is routed. Policy lives in ../routing.json.

    route_model.py route --host cursor --task "Rename the config loader"
    route_model.py run   --host codex  --task "..." [--cwd DIR] [--escalate] [--read-only]
    route_model.py probe --host devin                               # record which models serve now
    route_model.py ladder --host claude --class deep_reasoning      # print a ladder with the why
    route_model.py hook-claude                                      # Claude Code PreToolUse hook

Every route is a ladder, best first: the host's own models, the same class on the other hosts,
then entries that are always available (Grok in the personal Cursor plan, Devin's free model).
Devin Cloud sits on top of the ladder only when JEV judges the task hard AND long-horizon
(or --escalate is passed after cheaper tiers failed). `run` walks the ladder at runtime: an
out-of-credits, quota, rate-limit, usage-limit, auth or model-access failure on any provider
marks that model unavailable for a while and the same task moves to the next rung. A task fails
only when every rung failed.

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
HOSTS = ("claude", "codex", "cursor", "screddy", "devin")
FAMILIES = {"claude": "anthropic", "fable": "anthropic", "opus": "anthropic", "sonnet": "anthropic",
            "gpt": "openai", "codex": "openai", "grok": "xai", "composer": "cursor",
            "gemini": "google", "swe": "devin"}
AVAILABILITY_FILE = LOG_FILE.parent / "availability.json"
# Runtime failures that mean "this model can't serve right now, try the next one".
FAILURE_KINDS = [
    ("quota", re.compile(
        r"out of (credits?|tokens|usage)|insufficient (credits?|balance|funds|quota)|credit balance is too low|"
        r"not included in your (weekly |monthly )?(usage|plan)|hit your usage limit|usage limit (reached|exceeded)|"
        r"(weekly|monthly|daily) (usage )?limit|quota (exceeded|exhausted)|exceeded your (current )?quota|"
        r"upgrade to (pro|plus|max|a paid plan)|requires a (paid|pro) plan|billing|payment required|\b402\b|"
        r"spend(ing)? limit|you've reached your|limit reached", re.I)),
    ("rate_limit", re.compile(
        r"rate.?limit|too many requests|\b429\b|overloaded|\b529\b|at capacity|capacity (constraints|exceeded)|"
        r"server is busy|try again (later|in)", re.I)),
    ("auth", re.compile(
        r"not (logged|signed) in|log ?in (required|again|first)|please (log|sign) ?in|authentication (required|failed|error)|"
        r"unauthori[sz]ed|\b401\b|\b403\b|invalid (api[ _-]?key|token|credentials)|(token|session) (has )?expired|"
        r"no (api )?key (found|set|configured)|run [`']?[a-z-]+ (auth )?login", re.I)),
    ("model_unavailable", re.compile(
        r"model\b.{0,60}\b(is not available|not available|unavailable|not found|does not exist|not supported|unknown)|"
        r"(invalid|unknown|unsupported) model|no access to (this )?model|cannot use this model", re.I)),
]
MIN_CONFIDENCE, MIN_GAP = 0.80, 0.20
RUN_TIMEOUT = int(os.environ.get("MODEL_ROUTING_RUN_TIMEOUT", "1800"))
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


def jev_request(task, host, rules):
    levels = rules.get("difficulty_levels") or []
    return {
        "state": {"text": task[:MAX_TASK_CHARS],
                  "context": f"A {host} coding agent is about to delegate this sub-task to another model."},
        "questions": {
            "task_class": {
                "type": "choice",
                "instructions": ("Pick the class that best describes the work this delegated coding-agent "
                                 "sub-task needs. Judge by the work required, not by keywords."),
                "criteria": rules["classes"],
            },
            "difficulty": {
                "type": "score",
                "instructions": "How hard is this sub-task for a strong coding model?",
                "criteria": levels,
            },
            "execution": {
                "type": "choice",
                "instructions": "How does this sub-task need to be carried out?",
                "criteria": {
                    "focused": "One focused answer, review, or a bounded edit a model completes in a single pass.",
                    "long_horizon": ("Long-horizon autonomous engineering: many files or systems, running and "
                                     "iterating on builds and tests, likely hours of work."),
                },
            },
        },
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


def read_number(response, name, *keys):
    answer = (response.get("answers") or {}).get(name) or {}
    for key in keys:
        value = answer.get(key)
        if isinstance(value, (int, float)):
            return float(value)
        if isinstance(value, str):
            try:
                return float(value)
            except ValueError:
                pass
    return None


# ---- availability: models that failed for quota/auth/limits are skipped until their TTL ends ----

def load_availability():
    try:
        return json.loads(AVAILABILITY_FILE.read_text())
    except (OSError, ValueError):
        return {}


def mark(via, model, ok, kind="", reason=""):
    data = load_availability()
    data.setdefault(via, {})[model] = {"ok": ok, "kind": kind, "checked": time.time(), "reason": reason[:200]}
    try:
        AVAILABILITY_FILE.parent.mkdir(parents=True, exist_ok=True)
        AVAILABILITY_FILE.write_text(json.dumps(data, indent=1))
    except OSError:
        pass


def blocked(option, rules, known=None):
    known = load_availability() if known is None else known
    state = (known.get(option["via"]) or {}).get(option["model"])
    if not state or state.get("ok"):
        return False
    ttl = (rules.get("ttl_hours") or {}).get(state.get("kind") or "quota", 24)
    return time.time() - state.get("checked", 0) < ttl * 3600


def classify_failure(text):
    for kind, pattern in FAILURE_KINDS:
        match = pattern.search(text or "")
        if match:
            return kind, match.group(0)
    return None, None


# ---- the ladder ----

def tagged(entries, via):
    return [{**{k: v for k, v in e.items() if k != "alternate"}, "via": e.get("via", via)} for e in entries]


def ladder(rules, host, task_class, author=None, escalate=False):
    """Best-first list of rungs: [Devin tier], host models, other hosts, always-available."""
    rungs, notes = [], {}
    if escalate:
        rungs += tagged(rules["escalation"]["ladder"], "devin")
    own = rules["hosts"].get(host, {}).get(task_class) or []
    if own and own[0].get("alternate") and author and family(own[0]["model"]) == family(author):
        own, notes["cross_family"] = own[0]["alternate"], True
    rungs += tagged(own, host)
    for other in rules.get("cross_host_order", []):
        if other == host:
            continue
        others = [e for e in rules["hosts"].get(other, {}).get(task_class, [])
                  if not (notes.get("cross_family") and family(e["model"]) == family(author))]
        rungs += tagged(others[:1], other)
    rungs += tagged(rules.get("always_available", []), "devin")
    seen, unique = set(), []
    for rung in rungs:
        key = (rung["via"], rung["model"], rung.get("provider"))
        if key not in seen:
            seen.add(key)
            unique.append(rung)
    return unique, notes


def fallback_class(task):
    text = task.lower()
    for name, pattern in FALLBACK_HINTS:
        if re.search(pattern, text):
            return name
    return "implementation"


def judge(task, host, rules):
    """Return (task_class, difficulty, long_horizon, decision) from one JEV call (or the fallback)."""
    classes = rules["classes"]
    response, via = call_jev(jev_request(task, host, rules))
    decision = {"decided_by": "fallback", "jev_route": via, "confidence": None, "receipt": None,
                "jev_model": None, "jev_cost_usd": None}
    task_class, difficulty, long_horizon = None, None, None
    if response:
        choice, confidence, gap = read_choice(response, classes)
        difficulty = read_number(response, "difficulty", "score")
        execution = (response.get("answers") or {}).get("execution") or {}
        probs = execution.get("probabilities") or {}
        if "long_horizon" in probs:
            long_horizon = float(probs["long_horizon"])
        elif execution.get("choice") in ("long_horizon", "focused"):
            conf = float(execution.get("confidence") or 0)
            long_horizon = conf if execution["choice"] == "long_horizon" else 1 - conf
        decision.update(jev_route=via, receipt=response.get("id"), jev_model=response.get("model"),
                        jev_cost_usd=(response.get("usage") or {}).get("cost"),
                        confidence=round(confidence, 3), top_gap=round(gap, 3), jev_choice=choice,
                        difficulty=difficulty, long_horizon=long_horizon)
        if choice and confidence >= MIN_CONFIDENCE and gap >= MIN_GAP:
            task_class, decision["decided_by"] = choice, "jev"
        elif choice:
            # Uncertain: optimize for quality and take the strongest class.
            task_class, decision["decided_by"] = rules.get("uncertain_class", "deep_reasoning"), "jev-uncertain"
    if task_class is None:
        task_class = fallback_class(task)
    return task_class, difficulty, long_horizon, decision


def route(task, host, author=None, escalate=False):
    rules = policy()
    task_class, difficulty, long_horizon, decision = judge(task, host, rules)
    esc = rules["escalation"]
    eligible = task_class in esc["classes"] or host == "devin"
    judged_hard = (difficulty is not None and difficulty >= esc["min_difficulty"]
                   and long_horizon is not None and long_horizon >= esc["min_long_horizon"])
    use_devin = eligible and (escalate or judged_hard or host == "devin")
    decision["escalated"] = ("forced" if escalate else "jev" if judged_hard else "host") if use_devin else False
    rungs, notes = ladder(rules, host, task_class, author, use_devin)
    decision.update(notes)
    known = load_availability()
    skipped = [r["model"] for r in rungs if blocked(r, rules, known)]
    live = [r for r in rungs if not blocked(r, rules, known)] or rungs[-1:]
    pick = live[0]
    result = {"host": host, "task_class": task_class, **pick, **decision,
              "ladder": [f"{r['via']}:{r['model']}" for r in rungs]}
    if skipped:
        result["skipped_unavailable"] = skipped
    if pick["via"] == "claude":
        result["agent_alias"] = rules.get("claude_agent_aliases", {}).get(pick["model"])
    return result, live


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


def devin_bin():
    found = os.environ.get("MODEL_ROUTING_DEVIN_CLI") or which("devin")
    if found:
        return found
    builds = sorted(Path.home().glob(".screddys-ide/tools/devin/*/*/bin/devin"),
                    key=lambda p: [int(x) if x.isdigit() else 0 for x in p.parts[-4].split(".")])
    return str(builds[-1]) if builds else None


def served_devin(stdout, export=None):
    models = []
    if export and Path(export).exists():
        models = re.findall(r'"model_name"\s*:\s*"([^"]+)"', Path(export).read_text(errors="replace"))
    return sorted(set(models)), stdout.strip()[-4000:] or None


def command_for(rung, task, cwd, read_only=False):
    """Return (argv, stdin_text, parse) for one rung."""
    via, model = rung["via"], rung["model"]
    if via == "claude":
        mode = "plan" if read_only else os.environ.get("MODEL_ROUTING_CLAUDE_PERMISSION", "acceptEdits")
        return ([which("claude"), "-p", "--model", model, "--output-format", "json", "--permission-mode", mode],
                task, served_claude)
    if via == "codex":
        sandbox = "read-only" if read_only else os.environ.get("MODEL_ROUTING_CODEX_SANDBOX", "workspace-write")
        cmd = [which("codex"), "exec", "-m", model, "--json", "--skip-git-repo-check", "-s", sandbox, "-C", cwd]
        if rung.get("effort"):
            cmd[2:2] = ["-c", f"model_reasoning_effort={json.dumps(rung['effort'])}"]
        return cmd + ["-"], task, served_codex
    if via == "cursor":
        cmd = [os.environ.get("MODEL_ROUTING_CURSOR_CLI") or which("cursor-agent-personal", "cursor-agent"),
               "-p", "--model", model, "--output-format", "stream-json", "--trust"]
        if read_only:
            cmd += ["--mode", "ask"]
        return cmd + [task], None, served_cursor
    if via == "screddy":
        return ([os.environ.get("MODEL_ROUTING_T3") or str(Path.home() / ".screddys-ide/bin/t3"),
                 "thread", "start", "--provider", rung["provider"], "--model", model,
                 "--title", f"routed {rung.get('task_class', 'task')}", "--wait", "--json", cwd, "-"],
                task, served_screddy)
    # devin
    mode = "auto" if read_only else os.environ.get("MODEL_ROUTING_DEVIN_PERMISSION", "accept-edits")
    cmd = [devin_bin(), "-p", "--permission-mode", mode, "--prompt-file", "/dev/stdin"]
    if model == "devin-cloud":
        cmd[1:1] = ["--cloud"]
        return cmd, task, lambda out: (["devin-cloud"], out.strip()[-4000:] or None)
    export = str(Path(os.environ.get("TMPDIR", "/tmp")) / f"route-model-devin-{os.getpid()}-{time.time_ns()}.json")
    cmd[1:1] = ["--model", model, "--respect-workspace-trust", "false", "--export", export]
    return cmd, task, lambda out: served_devin(out, export)


def reported_error(via, stdout):
    """Some CLIs exit 0 but report a failed turn in their JSON."""
    try:
        if via == "claude":
            data = json.loads(stdout)
            return bool(data.get("is_error")), str(data.get("result") or "")
        if via == "screddy":
            data = json.loads(stdout)
            status = str(data.get("status") or "completed").lower()
            return status not in ("completed", "complete", "done", "success"), str(data.get("error") or data.get("reply") or "")
    except ValueError:
        return False, ""
    if via in ("codex", "cursor"):
        failed, completed, detail = False, False, ""
        for line in stdout.splitlines():
            try:
                event = json.loads(line)
            except ValueError:
                continue
            kind = str(event.get("type", ""))
            if kind == "turn.completed" or (kind == "result" and not event.get("is_error")):
                completed = True
            if kind in ("turn.failed", "error") or (kind == "result" and event.get("is_error")):
                failed = failed or kind != "error"
                err = event.get("error") or event.get("message") or event.get("result") or ""
                detail = err if isinstance(err, str) else json.dumps(err)
        # A Codex "error" event can be a transient reconnect; only an unfinished turn is a failure.
        return (failed or (bool(detail) and not completed)), detail
    return False, ""


def attempt(rung, task, cwd, read_only=False, timeout=RUN_TIMEOUT):
    cmd, stdin_text, parse = command_for(rung, task, cwd, read_only)
    started = time.time()
    if not cmd[0]:
        return {"ok": False, "kind": "auth", "reason": f"no {rung['via']} CLI on this machine",
                "exit": None, "served": [], "reply": None, "stderr": "", "seconds": 0.0}
    kwargs = {"input": stdin_text} if stdin_text is not None else {"stdin": subprocess.DEVNULL}
    try:
        out = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout, **kwargs)
    except subprocess.TimeoutExpired:
        return {"ok": False, "kind": "timeout", "reason": f"timed out after {timeout}s", "exit": None,
                "served": [], "reply": None, "stderr": "", "seconds": round(time.time() - started, 1)}
    except OSError as exc:
        return {"ok": False, "kind": "auth", "reason": f"{type(exc).__name__}: {exc}", "exit": None,
                "served": [], "reply": None, "stderr": "", "seconds": round(time.time() - started, 1)}
    try:
        served, reply = parse(out.stdout)
    except (ValueError, OSError, KeyError, TypeError):
        served, reply = [], None
    flagged, detail = reported_error(rung["via"], out.stdout)
    ok = out.returncode == 0 and not flagged
    kind, reason = (None, None) if ok else classify_failure("\n".join([detail, out.stderr, out.stdout]))
    if not ok and not kind:
        kind, reason = "error", (detail or out.stderr.strip() or f"exit {out.returncode}")[-200:]
    return {"ok": ok, "kind": kind, "reason": reason, "exit": out.returncode, "served": served,
            "reply": reply, "stderr": out.stderr[-400:], "seconds": round(time.time() - started, 1)}


def run(task, host, cwd, author=None, escalate=False, read_only=False):
    """Walk the ladder until a rung serves the task. Fails only when every rung failed."""
    rules = policy()
    choice, live = route(task, host, author, escalate)
    attempts, result = [], None
    for index, rung in enumerate(live):
        result = attempt({**rung, "task_class": choice["task_class"]}, task, cwd, read_only)
        record = {"via": rung["via"], "model": rung["model"], "ok": result["ok"], "exit": result["exit"],
                  "kind": result["kind"], "served_models": result["served"], "seconds": result["seconds"]}
        attempts.append(record)
        if result["ok"]:
            mark(rung["via"], rung["model"], True)
            break
        if result["kind"] in (rules.get("ttl_hours") or {}):
            mark(rung["via"], rung["model"], False, result["kind"], result["reason"] or "")
        nxt = live[index + 1] if index + 1 < len(live) else None
        log({"host": host, "mode": "fallback", "task_class": choice["task_class"],
             "from": f"{rung['via']}:{rung['model']}", "to": f"{nxt['via']}:{nxt['model']}" if nxt else None,
             "kind": result["kind"], "reason": (result["reason"] or "")[:200]}, task)
        print(f"route-model: {rung['via']}:{rung['model']} failed ({result['kind']}); "
              + (f"retrying on {nxt['via']}:{nxt['model']}" if nxt else "no rungs left"), file=sys.stderr)
    final = live[len(attempts) - 1]
    ok = bool(result and result["ok"])
    matched = ok and any(same_model(final["model"], s) for s in result["served"])
    entry = log({**choice, **{k: v for k, v in final.items() if k != "why"}, "why": final.get("why"),
                 "mode": "run", "ok": ok, "exhausted": not ok, "exit": result["exit"] if result else None,
                 "served_models": result["served"] if result else [], "served_matches_route": matched,
                 "fallbacks": len(attempts) - 1, "attempts": attempts}, task)
    entry["reply"] = ((result or {}).get("reply") or (result or {}).get("stderr") or "")[:400]
    return entry


def same_model(routed, served):
    """True when a served model id or display name is the routed one (Cursor reports display names)."""
    if routed == "devin-cloud":
        return served == "devin-cloud"
    a, b = routed.lower(), served.lower().replace(" ", "-")
    if a == b or a.startswith(b) or b.startswith(a):
        return True
    fam = re.match(r"[a-z]+(?:-[a-z]+)?", a.replace("claude-", "")).group(0).split("-")[0]
    return fam in b and re.findall(r"\d+", a)[:2] == re.findall(r"\d+", b)[:2]


def all_rungs(rules, host):
    """Every rung the host could reach, for probing."""
    rungs = []
    if host == "devin":
        rungs = tagged(rules["escalation"]["ladder"], "devin") + tagged(rules.get("always_available", []), "devin")
    for entries in rules["hosts"].get(host, {}).values():
        for e in entries:
            rungs += tagged([e], host) + tagged(e.get("alternate", []), host)
    seen, unique = set(), []
    for r in rungs:
        key = (r["via"], r["model"], r.get("provider"))
        if key not in seen and r["via"] == host:
            seen.add(key)
            unique.append(r)
    return unique


def probe(host, cwd):
    """Send a one-line prompt to every model the host can use and record which ones serve now."""
    results = {}
    for rung in all_rungs(policy(), host):
        res = attempt({**rung, "task_class": "probe"}, "Reply with exactly: OK", cwd, read_only=True, timeout=240)
        mark(rung["via"], rung["model"], res["ok"], res["kind"] or "", res["reason"] or "ok")
        results[rung["model"]] = "ok" if res["ok"] else f"{res['kind']}: {res['reason']}"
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
    choice, live = route(task, "claude")
    # The Agent tool only takes Claude models: use the best live Claude rung.
    rung = next((r for r in live if r["via"] == "claude"), None)
    aliases = policy().get("claude_agent_aliases", {})
    alias = aliases.get(rung["model"]) if rung else None
    choice = {**choice, **(rung or {}), "agent_alias": alias}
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
        p.add_argument("--escalate", action="store_true",
                       help="put Devin on top (use after cheaper tiers failed on a hard task)")
        if name == "run":
            p.add_argument("--cwd", default=os.getcwd())
            p.add_argument("--read-only", action="store_true", help="no edits: plan/ask/read-only modes")
    p = sub.add_parser("probe", help="record which of a host's models this account can use now")
    p.add_argument("--host", choices=HOSTS, required=True)
    p.add_argument("--cwd", default=os.getcwd())
    p = sub.add_parser("ladder", help="print the ladder for a host and class, with the why")
    p.add_argument("--host", choices=HOSTS, required=True)
    p.add_argument("--class", dest="task_class", required=True)
    p.add_argument("--escalate", action="store_true")
    sub.add_parser("hook-claude")
    args = parser.parse_args()
    if args.cmd == "hook-claude":
        return hook_claude()
    if args.cmd == "probe":
        print(json.dumps(probe(args.host, args.cwd), indent=1))
        return 0
    if args.cmd == "ladder":
        rules = policy()
        rungs, _ = ladder(rules, args.host, args.task_class, escalate=args.escalate or args.host == "devin")
        for r in rungs:
            flag = " (unavailable now)" if blocked(r, rules) else ""
            strength = f" [{r['effort']}]" if r.get("effort") else ""
            print(f"{r['via']}:{r['model']}{strength}{flag} - {r.get('why', '')}")
        return 0
    task = args.task if args.task is not None else sys.stdin.read()
    if not task.strip():
        parser.error("empty task")
    if args.cmd == "route":
        choice, _ = route(task, args.host, args.author, args.escalate)
        print(json.dumps(log({**choice, "mode": "route"}, task)))
        return 0
    entry = run(task, args.host, args.cwd, args.author, args.escalate, args.read_only)
    print(json.dumps(entry))
    return 0 if entry["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
