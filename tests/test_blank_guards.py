"""D4 kind 4 (CH0108, approved Dec 10 2026): a guard for a blank optional
setting, never reached when the setting is set, each with a test. The fixture
project leaves [backlog] tool, shipped_anchor, the design baseline and the
backlog file blank, so each guard is reached here; Smart CRM sets all of them,
and its state report is identical to Smart CRM's own (tests/golden/README.md).

Already covered elsewhere: promote cmd() (test_promote_config, empty command),
ship.py backlog keys (test_ship_config), pre_promote's design baseline
(test_pre_promote)."""
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

KIT = Path(__file__).resolve().parent.parent
ENGINE = KIT / "plugin" / "engine"
sys.path.insert(0, str(KIT / "tests"))
from fixture import make_project  # noqa: E402

PROMOTE = textwrap.dedent("""
    import sys
    sys.argv = ["promote.py"]
    sys.path.insert(0, {engine!r})
    import promote as p
    calls = []
    p.run = lambda cmd, capture=False: (calls.append(cmd), (0, ""))[1]
    p.pause = lambda n, title: None
    p.branch = lambda: "main"
    p.dirty_tracked = lambda: []
    {body}
""")


class BlankGuards(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.root = make_project(self._t.name)

    def tearDown(self):
        self._t.cleanup()

    def promote(self, body):
        return subprocess.run(
            [sys.executable, "-c", PROMOTE.format(engine=str(ENGINE), body=body)],
            cwd=self.root, capture_output=True, text=True, input="")

    def test_step_10_runs_no_backlog_tool_when_none_is_set(self):
        r = self.promote(textwrap.dedent("""
            p.dirty_tracked = lambda: ["app/version.js"]
            try:
                p.step10()
            except SystemExit:
                pass
            print("CALLS", calls)
        """))
        self.assertIn("CALLS []", r.stdout, r.stderr)

    def test_step_16b_stops_naming_the_missing_backlog_tool(self):
        # 16b reads the backlog file before the guard, as the original did.
        (self.root / "docs").mkdir()
        (self.root / "docs" / "BACKLOG.md").write_text("# Backlog\n")
        r = self.promote(textwrap.dedent("""
            p.production_hash = lambda: None
            p.step16b("deployed")
        """))
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn("sdlc.toml has no [backlog] tool to rewrite the header with.", r.stdout)

    def test_step_16c_skips_without_a_design_baseline(self):
        r = self.promote('p.step16c("deployed")')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("already done (no design baseline in sdlc.toml)", r.stdout)

    def pre_promote(self):
        r = subprocess.run([sys.executable, str(ENGINE / "pre_promote.py")],
                           cwd=self.root, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r.stdout

    def test_pre_promote_skips_only_the_backlog_tool_checks(self):
        out = self.pre_promote()
        self.assertIn("no [backlog] tool in sdlc.toml; drift, index and ID checks skipped", out)
        self.assertIn("no shipped ticket lingering in Next", out)   # still runs
        self.assertNotIn("index_report", out)
        self.assertNotIn("id_report", out)

    def test_pre_promote_inbox_without_a_backlog_file(self):
        self.assertIn("no docs/BACKLOG.md; no Inbox to triage", self.pre_promote())


if __name__ == "__main__":
    unittest.main()
