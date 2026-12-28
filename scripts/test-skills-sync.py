#!/usr/bin/env python3
"""Fixture tests for skills-sync.py: sources, hosts and state live in a temporary home."""
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile
import unittest

spec = importlib.util.spec_from_file_location("skills_sync", Path(__file__).with_name("skills-sync.py"))
sync = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sync)


def write_skill(root, name, body="Use when testing.", extra=None):
    folder = root / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "SKILL.md").write_text(f"---\nname: {name}\ndescription: {body}\n---\n# {name}\n")
    for rel, text in (extra or {}).items():
        (folder / rel).parent.mkdir(parents=True, exist_ok=True)
        (folder / rel).write_text(text)
    return folder


def git(cwd, *args):
    subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True,
                   env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
                        "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"})


class SkillsSyncTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.src = self.home / "src-repo"
        (self.src / "skills").mkdir(parents=True)
        write_skill(self.src / "skills", "alpha")
        write_skill(self.src / "skills", "beta", extra={"references/notes.md": "plain notes"})
        write_skill(self.src / "skills", "rs21-only")
        write_skill(self.src / "skills" / "grok-box", "box-only")
        git(self.src, "init", "-q", "-b", "main")
        git(self.src, "add", "-A")
        git(self.src, "commit", "-q", "-m", "init")
        self.config = {
            "sources": [{"id": "src", "repo": "owner/src", "checkout": "~/src-repo", "skills": "skills",
                         "overlays": {"grok-box": "skills/grok-box"}}],
            "exclude": ["rs21"],
            "hosts": [
                {"label": "Claude Code", "install": "~/.claude/skills", "reads": ["~/.claude/skills"]},
                {"label": "Codex", "install": "~/.agents/skills", "reads": ["~/.codex/skills", "~/.agents/skills"]},
            ],
            "manual_hosts": {"claude-ai": {"skip": [], "steps": "upload"}},
            "variants": {"grok-box": ["beta"]},
        }

    def run_sync(self, apply=True, notify=False):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = sync.run(self.config, self.home, apply, False, notify, True)
        return code, json.loads(out.getvalue())

    def host(self, report, label):
        return next(h for h in report["hosts"] if h["label"] == label)

    def test_missing_skills_are_linked_and_rs21_is_ignored(self):
        code, report = self.run_sync()
        claude = self.host(report, "Claude Code")
        self.assertEqual(sorted(claude["fixed"]), ["added alpha", "added beta"])
        link = self.home / ".claude/skills/alpha"
        self.assertTrue(link.is_symlink())
        self.assertEqual(link.resolve(), (self.src / "skills/alpha").resolve())
        self.assertFalse((self.home / ".claude/skills/rs21-only").exists())
        self.assertFalse((self.home / ".claude/skills/box-only").exists())
        self.assertEqual(report["shared_count"], 2)
        code, report = self.run_sync()
        self.assertEqual(code, 1)  # claude.ai still needs a manual upload
        self.assertEqual(self.host(report, "Claude Code")["fixed"], [])

    def test_stale_real_folder_is_backed_up_then_linked(self):
        write_skill(self.home / ".claude/skills", "alpha", body="Old local copy.")
        _, report = self.run_sync()
        self.assertIn("updated alpha", self.host(report, "Claude Code")["fixed"])
        self.assertTrue((self.home / ".claude/skills/alpha").is_symlink())
        backups = list((self.home / ".local/state/skills-sync/backups").glob("*/claude-code/alpha/SKILL.md"))
        self.assertEqual(len(backups), 1)
        self.assertIn("Old local copy", backups[0].read_text())

    def test_identical_copy_in_a_secondary_folder_counts_as_synced(self):
        (self.home / ".codex/skills").mkdir(parents=True)
        os.symlink(self.src / "skills/alpha", self.home / ".codex/skills/alpha")
        _, report = self.run_sync()
        self.assertEqual(self.host(report, "Codex")["fixed"], ["added beta"])

    def test_orphan_link_into_source_is_removed_but_other_links_kept(self):
        write_skill(self.src / "skills", "gone")
        claude = self.home / ".claude/skills"
        claude.mkdir(parents=True)
        os.symlink(self.src / "skills/gone", claude / "gone")
        (self.home / "elsewhere").mkdir()
        os.symlink(self.home / "elsewhere/missing", claude / "foreign")
        import shutil
        shutil.rmtree(self.src / "skills/gone")
        _, report = self.run_sync()
        self.assertIn("removed gone", self.host(report, "Claude Code")["fixed"])
        self.assertFalse((claude / "gone").is_symlink())
        self.assertTrue((claude / "foreign").is_symlink())

    def test_retired_source_links_are_removed_but_unrelated_links_kept(self):
        retired = self.home / "retired-skills"
        write_skill(retired / "skills", "tmn-only")
        self.config["retired_checkouts"] = ["~/retired-skills"]
        claude = self.home / ".claude/skills"
        claude.mkdir(parents=True)
        os.symlink(retired / "skills/tmn-only", claude / "tmn-only")
        os.symlink(retired / "skills/missing", claude / "tmn-gone")
        (self.home / "elsewhere").mkdir()
        write_skill(self.home / "elsewhere", "mine")
        os.symlink(self.home / "elsewhere/mine", claude / "mine")
        os.symlink(self.home / "elsewhere/missing", claude / "foreign")
        _, report = self.run_sync()
        fixed = self.host(report, "Claude Code")["fixed"]
        self.assertIn("removed tmn-only", fixed)
        self.assertIn("removed tmn-gone", fixed)
        self.assertFalse((claude / "tmn-only").is_symlink())
        self.assertFalse((claude / "tmn-gone").is_symlink())
        self.assertTrue((claude / "mine").is_symlink())
        self.assertTrue((claude / "foreign").is_symlink())

    def test_secret_or_personal_detail_holds_a_skill_back(self):
        token = "ghp_" + "A" * 36
        write_skill(self.src / "skills", "leaky", extra={"notes.md": f"token {token}"})
        write_skill(self.src / "skills", "personal", extra={"notes.md": "text me at shawn@personal.example"})
        terms = self.home / ".config/skills-sync/private-terms.txt"
        terms.parent.mkdir(parents=True)
        terms.write_text("# local\nshawn@personal.example\n")
        _, report = self.run_sync()
        self.assertIn("GitHub token", report["blocked"]["leaky"])
        self.assertIn("personal detail", report["blocked"]["personal"])
        self.assertFalse((self.home / ".claude/skills/leaky").exists())
        self.assertNotIn(token, json.dumps(report))

    def test_check_mode_changes_nothing(self):
        code, report = self.run_sync(apply=False)
        self.assertEqual(code, 1)
        self.assertFalse((self.home / ".claude/skills").exists())
        self.assertEqual(sorted(self.host(report, "Claude Code")["missing"]), ["alpha", "beta"])

    def test_upload_queue_and_mark_uploaded(self):
        _, report = self.run_sync()
        queue = report["manual"][0]
        self.assertEqual(queue["pending"], ["alpha", "beta"])
        self.assertIn("2 skills aren't on claude.ai yet", report["summary"])
        self.assertTrue((Path(queue["folder"]) / "beta.zip").exists())
        with contextlib.redirect_stdout(io.StringIO()):
            sync.mark_uploaded("claude-ai", self.config, self.home)
        code, report = self.run_sync()
        self.assertEqual(report["manual"][0]["pending"], [])
        self.assertEqual(len(self.host(report, "Claude Code")["ok"]), 2)
        self.assertEqual(code, 0)
        self.assertIn("Nothing needs you", report["summary"])

    def test_dirty_checkout_is_reported_not_touched(self):
        (self.src / "skills/alpha/SKILL.md").write_text("edited locally")
        info = sync.refresh_source(self.config["sources"][0], self.home, True)
        self.assertTrue(any("uncommitted" in p for p in info["problems"]))
        self.assertEqual((self.src / "skills/alpha/SKILL.md").read_text(), "edited locally")

    def test_summary_is_short_and_plain(self):
        self.config["exclude"] = []
        for i in range(40):
            write_skill(self.src / "skills", f"held-{i}", extra={"k.md": "sk-" + "x" * 30})
        _, report = self.run_sync()
        self.assertLessEqual(len(report["summary"]), 470)
        self.assertNotIn("**", report["summary"])

    def test_bundle_and_verify_dir_for_the_grok_box(self):
        out = self.home / "bundle.tgz"
        with contextlib.redirect_stdout(io.StringIO()):
            sync.bundle(out, self.config, self.home, "grok-box")
        with tarfile.open(out) as archive:
            names = archive.getnames()
            manifest = json.loads(archive.extractfile("manifest.json").read())
        self.assertIn("skills/box-only/SKILL.md", names)
        self.assertEqual(sorted(manifest), ["alpha", "beta", "box-only"])
        (self.home / "manifest.json").write_text(json.dumps(manifest))
        library = self.home / "library"
        write_skill(library, "alpha")
        write_skill(library, "beta", body="box variant")
        write_skill(library, "own-skill")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = sync.verify_dir(library, self.home / "manifest.json", self.config, True, "grok-box")
        result = json.loads(out.getvalue())
        self.assertEqual(code, 1)
        self.assertEqual(result["missing"], ["box-only"])
        self.assertEqual(result["stale"], [])
        self.assertEqual(result["local_only"], ["own-skill"])

    def test_plugin_skill_counts_for_its_host(self):
        self.config["hosts"][0]["plugin_skills"] = ["alpha"]
        _, report = self.run_sync()
        self.assertEqual(self.host(report, "Claude Code")["fixed"], ["added beta"])


if __name__ == "__main__":
    unittest.main(verbosity=1)
