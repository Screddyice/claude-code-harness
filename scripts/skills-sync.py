#!/usr/bin/env python3
"""Keep shared agent skills the same on every host, from git as the source of truth.

Usage:
  skills-sync.py check   [--config FILE] [--home DIR] [--json]
  skills-sync.py apply   [--config FILE] [--home DIR] [--notify] [--no-pull]
  skills-sync.py bundle  OUT.tgz [--host grok-box]   # source skills + manifest for a remote host
  skills-sync.py verify-dir DIR --manifest manifest.json [--host grok-box] [--skill-md-only]
  skills-sync.py mark-uploaded claude-ai|chatgpt
  skills-sync.py install-launchd [--weekday 1 --hour 9 --minute 15]

Source of truth is the git checkouts named in config/skills-sync.json (by default
Screddyice/claude-code-harness and Screddyice/smart-agents).
`apply` fast-forwards each clean checkout on its default branch (never pushes,
never resets), then for every local host (Claude Code, Cursor, Codex):

- a missing skill is linked into the host's install folder;
- a stale or broken copy is replaced by a link to the source; a real folder
  is moved to ~/.local/state/skills-sync/backups/<run>/ first;
- a link left behind by a skill the source deleted is removed, and so is a
  link into a retired checkout listed in retired_checkouts.

Hosts with no programmatic install (claude.ai, ChatGPT, Claude/Cursor cloud
environments, the Grok box) are reported with the exact manual step. For
claude.ai and ChatGPT, upload zips of changed skills are written under
~/.local/state/skills-sync/uploads/. A skill whose files look like they carry a
secret, a phone number, or a term from the local private-terms file
(~/.config/skills-sync/private-terms.txt, never in git) is never installed
or zipped; it is reported.
Skills whose name matches an `exclude` entry (RS21) are ignored everywhere.

With --notify the run texts one short plain summary through the iMessage
bridge's loopback /notify route. Exit code is 0 when everything is in sync
after the run, 1 when drift remains, 2 on a configuration error.
"""
import argparse
import datetime as dt
import hashlib
import io
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile

REPO = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = REPO / "config" / "skills-sync.json"
SKIP_NAMES = {".DS_Store", "__pycache__", ".git", "node_modules"}
SECRET_PATTERNS = [
    ("GitHub token", re.compile(r"\b(ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{30,}|\bgithub_pat_[A-Za-z0-9_]{40,}")),
    ("API key", re.compile(r"\bsk-(ant-|proj-|or-)?[A-Za-z0-9_-]{24,}")),
    ("Slack token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}")),
    ("AWS key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("Vercel token", re.compile(r"\bvc[pk]_[A-Za-z0-9]{20,}")),
    ("Google key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("private key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("bearer token", re.compile(r"Bearer\s+[A-Za-z0-9._~+/=-]{32,}")),
    ("phone number", re.compile(r"(?<![\w.-])\+1[ -.]?\(?\d{3}\)?[ -.]?\d{3}[ -.]?\d{4}\b")),
]
UPLOAD_LABELS = {"claude-ai": "claude.ai", "chatgpt": "ChatGPT"}
TEXT_SUFFIXES = {".md", ".mdc", ".txt", ".json", ".yaml", ".yml", ".toml", ".py", ".sh", ".mjs", ".js",
                 ".ts", ".tsx", ".html", ".css", ".csv", ".env", ".ini", ".cfg", ""}


def expand(path, home):
    text = str(path)
    if text.startswith("~/"):
        return Path(home) / text[2:]
    return Path(text)


def load_config(path):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError) as error:
        print(f"config error: {error}", file=sys.stderr)
        raise SystemExit(2)


def excluded(name, config):
    low = name.lower()
    return any(term.lower() in low for term in config.get("exclude", []))


def iter_files(root):
    root = Path(root)
    for dirpath, dirnames, filenames in os.walk(root, followlinks=True):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_NAMES)
        for filename in sorted(filenames):
            if filename in SKIP_NAMES or filename.endswith(".pyc"):
                continue
            path = Path(dirpath) / filename
            yield path.relative_to(root).as_posix(), path


def tree_hash(root, skill_md_only=False):
    """Content hash of a skill folder: names and bytes, nothing else."""
    digest = hashlib.sha256()
    count = 0
    for rel, path in iter_files(root):
        if skill_md_only and rel != "SKILL.md":
            continue
        try:
            data = path.read_bytes()
        except OSError:
            continue
        digest.update(rel.encode() + b"\0" + hashlib.sha256(data).digest())
        count += 1
    return digest.hexdigest() if count else ""


def private_terms(config, home):
    """Personal details that must never ship in a skill, from a local file outside git."""
    path = expand(config.get("private_terms_file", "~/.config/skills-sync/private-terms.txt"), home)
    try:
        lines = path.read_text().splitlines()
    except OSError:
        return []
    return [line.strip().lower() for line in lines if line.strip() and not line.startswith("#")]


def scan_skill(root, terms=()):
    """Return the first reason this skill should not be copied anywhere, or ''."""
    for rel, path in iter_files(root):
        if path.suffix.lower() not in TEXT_SUFFIXES:
            continue
        try:
            text = path.read_text(errors="ignore")
        except OSError:
            continue
        for label, pattern in SECRET_PATTERNS:
            if pattern.search(text):
                return f"{label} in {rel}"
        low = text.lower()
        for term in terms:
            if term in low:
                return f"a personal detail in {rel}"
    return ""


def git(checkout, *args, timeout=120):
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    result = subprocess.run(["git", "-C", str(checkout), *args], capture_output=True, text=True,
                            timeout=timeout, env=env)
    return result.returncode, result.stdout.strip(), result.stderr.strip()


def refresh_source(source, home, pull):
    """Fast-forward a clean checkout on its default branch. Never pushes or resets."""
    checkout = expand(source["checkout"], home)
    info = {"id": source["id"], "repo": source.get("repo", ""), "checkout": str(checkout), "problems": []}
    if not (checkout / ".git").exists():
        info["problems"].append(f"{source.get('repo') or source['id']} is not checked out at {checkout}")
        return info
    branch = source.get("branch", "main")
    if pull:
        code, _, err = git(checkout, "fetch", "--quiet", "origin", branch)
        if code:
            info["problems"].append(f"could not fetch {source.get('repo')}: {err[:120]}")
    _, current, _ = git(checkout, "rev-parse", "--abbrev-ref", "HEAD")
    _, dirty, _ = git(checkout, "status", "--porcelain", "--untracked-files=no")
    _, behind, _ = git(checkout, "rev-list", "--count", f"HEAD..origin/{branch}")
    if pull and current == branch and not dirty and behind not in ("", "0"):
        code, _, err = git(checkout, "merge", "--ff-only", "--quiet", f"origin/{branch}")
        if code:
            info["problems"].append(f"{source.get('repo')} could not fast-forward: {err[:120]}")
        else:
            info["pulled"] = int(behind)
            behind = "0"
    if current != branch:
        info["problems"].append(f"{source.get('repo')} checkout is on {current}, not {branch}")
    if dirty:
        info["problems"].append(f"{source.get('repo')} checkout has uncommitted changes")
    if behind not in ("", "0"):
        info["problems"].append(f"{source.get('repo')} checkout is {behind} commits behind origin/{branch}")
    _, head, _ = git(checkout, "rev-parse", "--short", "HEAD")
    info["head"] = head
    return info


def source_skills(config, home, host=None):
    """name -> {"path", "source", "hash"} for the shared set, with any host overlay applied."""
    skills = {}
    for source in config["sources"]:
        checkout = expand(source["checkout"], home)
        roots = [checkout / source.get("skills", "skills")]
        overlay = (source.get("overlays") or {}).get(host or "")
        if overlay:
            roots.append(checkout / overlay)
        for root in roots:
            if not root.is_dir():
                continue
            for entry in sorted(root.iterdir()):
                if not (entry / "SKILL.md").is_file() or excluded(entry.name, config):
                    continue
                skills[entry.name] = {"path": entry, "source": source["id"], "repo": source.get("repo", "")}
    return skills


def resolved_root(path):
    path = Path(path)
    try:
        return str(path.resolve())
    except OSError:
        return str(path.absolute())


def under_root(target, root):
    root = root.rstrip(os.sep)
    return target == root or target.startswith(root + os.sep)


def host_entry(dirs, name):
    """First folder entry for a skill across the folders a host reads."""
    for folder in dirs:
        path = folder / name
        if path.is_symlink() or path.exists():
            return path
    return None


def check_host(host, skills, home, managed_elsewhere, hashes):
    dirs = [expand(d, home) for d in host["reads"]]
    install = expand(host["install"], home)
    result = {"label": host["label"], "install": str(install), "ok": [], "missing": [], "stale": [],
              "broken": [], "orphans": [], "elsewhere": []}
    from_plugin = set(host.get("plugin_skills", []))
    for name, skill in sorted(skills.items()):
        entry = host_entry(dirs, name)
        if entry is None and name in from_plugin:
            result["ok"].append(name)
            continue
        if entry is None:
            result["missing"].append(name)
            continue
        if entry.is_symlink() and not entry.exists():
            result["broken"].append((name, str(entry)))
            continue
        if entry.resolve() == skill["path"].resolve():
            result["ok"].append(name)
            continue
        want = hashes.setdefault(str(skill["path"]), tree_hash(skill["path"]))
        if tree_hash(entry) == want:
            result["ok"].append(name)
        elif name in managed_elsewhere:
            result["elsewhere"].append(name)
        else:
            result["stale"].append((name, str(entry)))
    checkouts = [resolved_root(s) for s in host.get("_source_roots", [])]
    retired = [resolved_root(s) for s in host.get("_retired_roots", [])]
    for folder in dirs:
        if not folder.is_dir():
            continue
        for entry in folder.iterdir():
            if entry.name in skills or not entry.is_symlink():
                continue
            target = os.path.realpath(entry)
            under_source = any(under_root(target, c) for c in checkouts)
            under_retired = any(under_root(target, c) for c in retired)
            # Drop links into a source this config no longer lists, even when the
            # old checkout is still on disk. Leave unrelated user symlinks alone.
            if under_retired or (not os.path.exists(target) and under_source):
                result["orphans"].append(str(entry))
    return result


def backup_dir(home, run_id):
    return expand("~/.local/state/skills-sync/backups", home) / run_id


def link(path, target):
    tmp = path.with_name(f".{path.name}.skills-sync-tmp")
    if tmp.is_symlink() or tmp.exists():
        tmp.unlink()
    os.symlink(str(target), str(tmp))
    os.replace(str(tmp), str(path))


def fix_host(result, skills, home, run_id):
    install = Path(result["install"])
    install.mkdir(parents=True, exist_ok=True)
    fixed = []
    for name in list(result["missing"]):
        link(install / name, skills[name]["path"])
        fixed.append(f"added {name}")
        result["missing"].remove(name)
    for name, where in list(result["broken"]) + list(result["stale"]):
        path = Path(where)
        if path.is_symlink():
            link(path, skills[name]["path"])
        else:
            dest = backup_dir(home, run_id) / result["label"].replace(" ", "-").lower() / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(path), str(dest))
            link(path, skills[name]["path"])
        fixed.append(f"updated {name}")
    result["stale"], result["broken"] = [], []
    for where in list(result["orphans"]):
        os.unlink(where)
        fixed.append(f"removed {Path(where).name}")
    result["orphans"] = []
    return fixed


def plugin_status(plugin, home):
    """Compare an installed Claude Code plugin version with its source checkout."""
    installed = expand("~/.claude/plugins/installed_plugins.json", home)
    want_file = expand(plugin["manifest"], home)
    try:
        want = json.loads(want_file.read_text()).get("version", "")
        rows = json.loads(installed.read_text()).get("plugins", {}).get(plugin["id"], [])
    except (OSError, ValueError):
        return {"id": plugin["id"], "state": "unknown"}
    have = sorted({str(r.get("version", "")) for r in rows})
    state = "ok" if want and want in have else ("missing" if not rows else "stale")
    return {"id": plugin["id"], "state": state, "want": want, "have": have, "update": plugin.get("update", "")}


def upload_queue(target, skills, home, hashes):
    """Zip skills whose content changed since the last mark-uploaded for claude.ai or ChatGPT."""
    state_file = expand(f"~/.local/state/skills-sync/uploaded-{target}.json", home)
    try:
        uploaded = json.loads(state_file.read_text())
    except (OSError, ValueError):
        uploaded = {}
    out = expand(f"~/.local/state/skills-sync/uploads/{target}", home)
    if out.exists():
        shutil.rmtree(out)
    pending = []
    for name, skill in sorted(skills.items()):
        want = hashes.setdefault(str(skill["path"]), tree_hash(skill["path"]))
        if uploaded.get(name) == want:
            continue
        out.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(out / f"{name}.zip", "w", zipfile.ZIP_DEFLATED) as archive:
            for rel, path in iter_files(skill["path"]):
                archive.write(path, f"{name}/{rel}")
        pending.append(name)
    return {"target": target, "pending": pending, "folder": str(out)}


def mark_uploaded(target, config, home):
    skills = source_skills(config, home)
    state_file = expand(f"~/.local/state/skills-sync/uploaded-{target}.json", home)
    state_file.parent.mkdir(parents=True, exist_ok=True)
    state_file.write_text(json.dumps({n: tree_hash(s["path"]) for n, s in skills.items()}, indent=1))
    print(f"marked {len(skills)} skills as uploaded to {target}")


def summary_text(report):
    """One short plain text for Shawn: synced, fixed, and what needs him."""
    hosts = report["hosts"]
    fixed = sum(len(h.get("fixed", [])) for h in hosts)
    drift = [h["label"] for h in hosts if h["missing"] or h["stale"] or h["broken"] or h["orphans"]]
    ok = [h["label"] for h in hosts if h["label"] not in drift]
    lines = [f"Weekly skills check: {report['shared_count']} shared skills."]
    if ok:
        lines.append("In sync: " + ", ".join(ok) + ".")
    if fixed:
        lines.append(f"Fixed {fixed} out-of-date or missing skills on this Mac.")
    needs = list(report.get("needs_shawn", []))
    if drift:
        needs.insert(0, "still out of sync on " + ", ".join(drift) + " (see the log)")
    if needs:
        lines.append("Needs you: " + "; ".join(needs) + ".")
    else:
        lines.append("Nothing needs you.")
    text = " ".join(lines)
    return text if len(text) <= 470 else text[:466].rsplit(" ", 1)[0] + "..."


def send_notify(text, home, config):
    bridge = expand(config.get("notify", {}).get("bridge_config", "~/.screddys-ide/imessage-bridge.json"), home)
    try:
        conf = json.loads(bridge.read_text())
    except (OSError, ValueError):
        return "bridge config unreadable"
    token = conf.get("webhookToken", "")
    port = conf.get("listenPort", 4319)
    url = f"http://127.0.0.1:{port}/bluebubbles/{token}/notify"
    body = json.dumps({"text": text, "source": "skills-sync"}).encode()
    request = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return f"notify {response.status}"
    except Exception as error:  # report, never print the URL (it holds the token)
        return f"notify failed: {type(error).__name__} {getattr(error, 'code', '')}".strip()


def run(config, home, apply, pull, notify, as_json):
    run_id = dt.datetime.now().strftime("%Y%m%dT%H%M%S")
    sources = [refresh_source(s, home, pull and apply) for s in config["sources"]]
    skills = source_skills(config, home)
    blocked = {}
    terms = private_terms(config, home)
    for name, skill in list(skills.items()):
        reason = scan_skill(skill["path"], terms)
        if reason:
            blocked[name] = reason
            del skills[name]
    managed_elsewhere = config.get("managed_elsewhere", {})
    hashes = {}
    roots = [str(expand(s["checkout"], home)) for s in config["sources"]]
    retired = [str(expand(p, home)) for p in config.get("retired_checkouts", [])]
    report = {"run": run_id, "sources": sources, "shared_count": len(skills), "blocked": blocked,
              "hosts": [], "plugins": [], "manual": [], "needs_shawn": []}
    for host in config["hosts"]:
        host = {**host, "_source_roots": roots, "_retired_roots": retired}
        result = check_host(host, skills, home, managed_elsewhere, hashes)
        if apply:
            result["fixed"] = fix_host(result, skills, home, run_id)
            result["ok"] = sorted(set(result["ok"]) | {f.split(" ", 1)[1] for f in result["fixed"]
                                                       if not f.startswith("removed")})
        report["hosts"].append(result)
    for plugin in config.get("plugins", []):
        report["plugins"].append(plugin_status(plugin, home))
    for target in ("claude-ai", "chatgpt"):
        spec = (config.get("manual_hosts") or {}).get(target)
        if not spec:
            continue
        portable = {n: s for n, s in skills.items() if not excluded(n, {"exclude": spec.get("skip", [])})}
        queue = upload_queue(target, portable, home, hashes) if apply else {"target": target, "pending": []}
        queue["steps"] = spec["steps"]
        report["manual"].append(queue)
    for item in config.get("report_only", []):
        report["manual"].append({"target": item["label"], "steps": item["steps"], "pending": []})
    for source in sources:
        report["needs_shawn"].extend(source["problems"])
    for name, reason in blocked.items():
        report["needs_shawn"].append(f"{name} was held back ({reason})")
    for plugin in report["plugins"]:
        if plugin["state"] != "ok":
            report["needs_shawn"].append(f"{plugin['id']} plugin is {plugin['state']}: {plugin['update']}")
    for host in report["hosts"]:
        for name in host["elsewhere"]:
            hint = managed_elsewhere[name]
            report["needs_shawn"].append(f"{name} is out of date in {host['label']}: run {hint}")
    pending = [m for m in report["manual"] if m.get("pending")]
    if pending:
        names = " and ".join(UPLOAD_LABELS.get(m["target"], m["target"]) for m in pending)
        most = max(len(m["pending"]) for m in pending)
        report["needs_shawn"].append(f"{most} skills aren't on {names} yet (they have no upload API; "
                                     f"zips are ready in ~/.local/state/skills-sync/uploads)")
    report["needs_shawn"] = list(dict.fromkeys(report["needs_shawn"]))
    report["summary"] = summary_text(report)
    state = expand("~/.local/state/skills-sync", home)
    state.mkdir(parents=True, exist_ok=True)
    (state / "last-run.json").write_text(json.dumps(report, indent=1, default=str))
    if notify:
        report["notify"] = send_notify(report["summary"], home, config)
        (state / "last-run.json").write_text(json.dumps(report, indent=1, default=str))
    if as_json:
        print(json.dumps(report, indent=1, default=str))
    else:
        print_report(report)
    drift = any(h["missing"] or h["stale"] or h["broken"] or h["orphans"] for h in report["hosts"])
    return 1 if drift or report["needs_shawn"] else 0


def print_report(report):
    print(f"skills-sync run {report['run']}: {report['shared_count']} shared skills")
    for source in report["sources"]:
        extra = f", pulled {source['pulled']}" if source.get("pulled") else ""
        print(f"  source {source['repo'] or source['id']} @ {source.get('head', '?')}{extra}")
    for host in report["hosts"]:
        print(f"- {host['label']}: {len(host['ok'])} ok, {len(host['missing'])} missing, "
              f"{len(host['stale'])} stale, {len(host['broken'])} broken, {len(host['orphans'])} orphaned")
        for line in host.get("fixed", []):
            print(f"    fixed: {line}")
        for name in host["missing"]:
            print(f"    missing: {name}")
        for name, where in host["stale"] + host["broken"]:
            print(f"    stale: {name} ({where})")
    for plugin in report["plugins"]:
        print(f"- plugin {plugin['id']}: {plugin['state']} (have {plugin.get('have')}, source {plugin.get('want')})")
    for item in report["manual"]:
        pending = f": {len(item['pending'])} to upload from {item.get('folder')}" if item.get("pending") else ""
        print(f"- {item['target']} (manual){pending}\n    {item['steps']}")
    for name, reason in report["blocked"].items():
        print(f"- held back {name}: {reason}")
    print("summary: " + report["summary"])
    if report.get("notify"):
        print(report["notify"])


def bundle(out, config, home, host):
    skills = source_skills(config, home, host)
    terms = private_terms(config, home)
    manifest = {}
    with tarfile.open(out, "w:gz") as archive:
        for name, skill in sorted(skills.items()):
            if scan_skill(skill["path"], terms):
                continue
            manifest[name] = {"source": skill["repo"], "hash": tree_hash(skill["path"]),
                              "skill_md": tree_hash(skill["path"], skill_md_only=True)}
            for rel, path in iter_files(skill["path"]):
                archive.add(str(path), f"skills/{name}/{rel}")
        data = json.dumps(manifest, indent=1).encode()
        info = tarfile.TarInfo("manifest.json")
        info.size = len(data)
        archive.addfile(info, io.BytesIO(data))
    print(f"bundled {len(manifest)} skills into {out}")


def verify_dir(folder, manifest_file, config, skill_md_only, host):
    manifest = json.loads(Path(manifest_file).read_text())
    variants = set((config.get("variants") or {}).get(host or "", []))
    folder = Path(folder)
    missing, stale, ok = [], [], []
    for name, meta in sorted(manifest.items()):
        path = folder / name
        if not (path / "SKILL.md").exists():
            missing.append(name)
        elif name in variants:
            ok.append(name)
        elif tree_hash(path, skill_md_only) == (meta["skill_md"] if skill_md_only else meta["hash"]):
            ok.append(name)
        else:
            stale.append(name)
    local_only = sorted(p.name for p in folder.iterdir() if (p / "SKILL.md").exists() and p.name not in manifest)
    print(json.dumps({"ok": len(ok), "missing": missing, "stale": stale, "variants": sorted(variants),
                      "local_only": local_only}, indent=1))
    return 1 if missing or stale else 0


def install_launchd(home, weekday, hour, minute):
    label = "com.screddy.skills-sync"
    log_dir = expand("~/.local/state/skills-sync", home)
    log_dir.mkdir(parents=True, exist_ok=True)
    plist = {
        "Label": label,
        "ProgramArguments": ["/usr/bin/python3", str(Path(__file__).resolve()), "apply", "--notify"],
        "EnvironmentVariables": {"HOME": str(home), "GIT_TERMINAL_PROMPT": "0",
                                 "PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"},
        "StartCalendarInterval": {"Weekday": weekday, "Hour": hour, "Minute": minute},
        "RunAtLoad": False,
        "StandardOutPath": str(log_dir / "sync.log"),
        "StandardErrorPath": str(log_dir / "sync.err"),
    }
    path = expand(f"~/Library/LaunchAgents/{label}.plist", home)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(plistlib.dumps(plist))
    print(f"wrote {path}; load with: launchctl bootstrap gui/$(id -u) {path}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=["check", "apply", "bundle", "verify-dir", "mark-uploaded",
                                            "install-launchd"])
    parser.add_argument("target", nargs="?")
    parser.add_argument("--config", default=str(DEFAULT_CONFIG))
    parser.add_argument("--home", default=os.path.expanduser("~"))
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--notify", action="store_true")
    parser.add_argument("--no-pull", action="store_true")
    parser.add_argument("--host")
    parser.add_argument("--manifest")
    parser.add_argument("--skill-md-only", action="store_true")
    parser.add_argument("--weekday", type=int, default=1)
    parser.add_argument("--hour", type=int, default=9)
    parser.add_argument("--minute", type=int, default=15)
    args = parser.parse_args(argv)
    home = Path(args.home)
    config = load_config(args.config)
    if args.command in ("check", "apply"):
        return run(config, home, args.command == "apply", not args.no_pull, args.notify, args.json)
    if args.command == "bundle":
        bundle(args.target or "skills-bundle.tgz", config, home, args.host)
        return 0
    if args.command == "verify-dir":
        return verify_dir(args.target, args.manifest, config, args.skill_md_only, args.host)
    if args.command == "mark-uploaded":
        if args.target not in ("claude-ai", "chatgpt"):
            parser.error("mark-uploaded needs claude-ai or chatgpt")
        mark_uploaded(args.target, config, home)
        return 0
    install_launchd(home, args.weekday, args.hour, args.minute)
    return 0


if __name__ == "__main__":
    sys.exit(main())
