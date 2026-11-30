#!/usr/bin/env python3
"""Fixture tests for sync-cursor.py: every path lives in a temporary home."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest

spec = importlib.util.spec_from_file_location(
    "sync_cursor", Path(__file__).with_name("sync-cursor.py"))
sync = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sync)

SECRET = "fixture-secret-value-0123456789abcdef"


class SyncCursorTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        (self.home / ".claude" / "rules").mkdir(parents=True)
        (self.home / ".cursor" / "rules").mkdir(parents=True)
        (self.home / ".claude" / "CLAUDE.md").write_text("# Global rules\n\nFix it, don't report it.\n")
        (self.home / ".claude" / "rules" / "same.md").write_text("same rule\n")
        (self.home / ".claude" / "rules" / "only-claude.md").write_text("claude-only rule\n")
        (self.home / ".claude" / "rules" / "edited.md").write_text("claude wording\n")
        (self.home / ".claude" / "rules" / "edited.md.bak-old").write_text("ignored backup\n")
        (self.home / ".cursor" / "rules" / "same.mdc").write_text("same rule\n")
        (self.home / ".cursor" / "rules" / "edited.mdc").write_text("cursor wording\n")
        (self.home / ".cursor" / "rules" / "only-claude.md").write_text("plain .md is not loaded\n")
        (self.home / ".claude.json").write_text(json.dumps({"mcpServers": {
            "plain-http": {"type": "http", "url": "https://plain.example/mcp", "timeout": 900000},
            "plain-stdio": {"type": "stdio", "command": "tool", "args": ["serve"],
                            "env": {"UV_HTTP_TIMEOUT": "300"}, "cwd": "/srv/tool"},
            "with-header": {"type": "http", "url": "https://secret.example/mcp",
                            "headers": {"Authorization": f"Bearer {SECRET}"}},
            "with-helper": {"type": "http", "url": "https://helper.example/mcp",
                            "headersHelper": "mcp-headers.py x-api-key SOME_KEY"},
            "with-token-env": {"command": "npx", "args": ["thing"], "env": {"API_TOKEN": SECRET}},
            "unmatched-header": {"type": "http", "url": "https://unmatched.example/mcp",
                                 "headers": {"x-api-key": "not-in-the-env-file-0123456789"}},
            "helper-scheme": {"type": "http", "url": "https://scheme.example/mcp",
                              "headersHelper": "/x/mcp-headers.py Authorization OTHER_KEY Bearer"},
            "key-in-url": {"type": "http", "url": f"https://q.example/mcp?user=me&api_key={SECRET}"},
            "token-in-args": {"command": "npx", "args": ["thing", "--token", SECRET]},
            "token-flag-joined": {"command": "npx", "args": [f"--api-key={SECRET}"]},
            "renamed-mcp": {"type": "http", "url": "https://renamed.example/mcp"},
            "same-url": {"type": "http", "url": "https://kept.example/mcp"},
            "existing": {"type": "http", "url": "https://changed.example/mcp"},
        }}))
        (self.home / "projects").mkdir()
        (self.home / "projects" / ".env").write_text(
            f"# fixture\nOTHER=nothing\nMATCHED_TOKEN={SECRET}\nHELPER_KEY=unused\n")
        self.cursor_servers = {
            "existing": {"url": "https://original.example/mcp", "headers": {"X": "keep"}},
            "renamed": {"url": "https://other.example/mcp"},
            "kept": {"url": "https://kept.example/mcp/"},
        }
        (self.home / ".cursor" / "mcp.json").write_text(json.dumps({"mcpServers": self.cursor_servers}))

    def run_sync(self, apply):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = sync.main(["apply" if apply else "check", "--home", str(self.home)])
        return code, out.getvalue()

    def cursor_mcp(self):
        return json.loads((self.home / ".cursor" / "mcp.json").read_text())["mcpServers"]

    def test_check_reports_changes_and_writes_nothing(self):
        before = sorted(p.relative_to(self.home) for p in self.home.rglob("*"))
        code, out = self.run_sync(apply=False)
        self.assertEqual(code, 1)
        self.assertIn("claude-global.mdc", out)
        self.assertIn("plain-http", out)
        self.assertEqual(before, sorted(p.relative_to(self.home) for p in self.home.rglob("*")))

    def test_apply_writes_global_rule_and_missing_rule_files_only(self):
        self.assertEqual(self.run_sync(apply=True)[0], 0)
        rules = self.home / ".cursor" / "rules"
        global_rule = (rules / "claude-global.mdc").read_text()
        self.assertTrue(global_rule.startswith("---\n"))
        self.assertIn("alwaysApply: true", global_rule)
        self.assertIn("Fix it, don't report it.", global_rule)
        self.assertIn("claude-only rule", (rules / "claude-only-claude.mdc").read_text())
        self.assertFalse((rules / "claude-same.mdc").exists())
        self.assertFalse((rules / "claude-edited.mdc").exists())
        self.assertFalse(any("bak" in p.name for p in rules.iterdir() if p.name.startswith("claude-")))
        self.assertEqual((rules / "edited.mdc").read_text(), "cursor wording\n")
        self.assertEqual((rules / "only-claude.md").read_text(), "plain .md is not loaded\n")

    def test_reports_cursor_rule_that_differs_from_claude(self):
        _, out = self.run_sync(apply=False)
        self.assertIn("edited.mdc", out)

    def test_apply_adds_only_credential_free_servers(self):
        _, out = self.run_sync(apply=True)
        servers = self.cursor_mcp()
        self.assertEqual(servers["plain-http"], {"url": "https://plain.example/mcp"})
        self.assertEqual(servers["plain-stdio"], {
            "command": "tool", "args": ["serve"], "env": {"UV_HTTP_TIMEOUT": "300"}, "cwd": "/srv/tool"})
        self.assertEqual(servers["with-header"], {
            "url": "https://secret.example/mcp",
            "headers": {"Authorization": "Bearer ${env:MATCHED_TOKEN}"}})
        self.assertEqual(servers["with-helper"], {
            "url": "https://helper.example/mcp", "headers": {"x-api-key": "${env:SOME_KEY}"}})
        self.assertEqual(servers["with-token-env"], {
            "command": "npx", "args": ["thing"], "env": {"API_TOKEN": "${env:MATCHED_TOKEN}"}})
        self.assertIn("MATCHED_TOKEN", out)
        for name in ("unmatched-header", "key-in-url", "token-in-args", "token-flag-joined"):
            self.assertNotIn(name, servers)
            self.assertIn(name, out)
        written = (self.home / ".cursor" / "mcp.json").read_text()
        self.assertNotIn(SECRET, written)
        self.assertNotIn(SECRET, out)
        self.assertNotIn("not-in-the-env-file-0123456789", written)
        self.assertNotIn("not-in-the-env-file-0123456789", out)
        self.assertEqual(servers["helper-scheme"]["headers"], {"Authorization": "Bearer ${env:OTHER_KEY}"})

    def test_existing_cursor_servers_are_kept_and_not_duplicated(self):
        self.run_sync(apply=True)
        servers = self.cursor_mcp()
        for name, value in self.cursor_servers.items():
            self.assertEqual(servers[name], value)
        self.assertNotIn("renamed-mcp", servers)
        self.assertNotIn("same-url", servers)

    def test_apply_backs_up_changed_files_and_is_idempotent(self):
        original = (self.home / ".cursor" / "mcp.json").read_text()
        self.run_sync(apply=True)
        backups = list((self.home / ".cursor").glob("mcp.json.bak-sync-cursor-*"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_text(), original)
        code, out = self.run_sync(apply=False)
        self.assertEqual(code, 0, out)
        self.assertEqual(self.run_sync(apply=True)[0], 0)
        self.assertEqual(len(list((self.home / ".cursor").glob("mcp.json.bak-sync-cursor-*"))), 1)

    def test_updates_generated_rule_when_claude_md_changes(self):
        self.run_sync(apply=True)
        (self.home / ".claude" / "CLAUDE.md").write_text("# Global rules\n\nNew rule.\n")
        self.assertEqual(self.run_sync(apply=False)[0], 1)
        self.run_sync(apply=True)
        self.assertIn("New rule.", (self.home / ".cursor" / "rules" / "claude-global.mdc").read_text())

    def test_missing_cursor_mcp_file_is_created(self):
        (self.home / ".cursor" / "mcp.json").unlink()
        self.assertEqual(self.run_sync(apply=True)[0], 0)
        self.assertIn("plain-http", self.cursor_mcp())


if __name__ == "__main__":
    unittest.main()
