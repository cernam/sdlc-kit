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



class NoBacklogFile(unittest.TestCase):
    """CH0121 (sdlc-kit #20, widened, D2): promote with no backlog file. The
    fixture has no docs/BACKLOG.md and no [backlog] tool: nothing is configured,
    so steps 10, 12 and 16b skip with a line. With the tool set (as Smart CRM's
    is today) a missing file is an accident, so each reader stops naming it.
    On da2b265 each of these crashed with FileNotFoundError (R1 to R4)."""

    setUp, tearDown, promote = BlankGuards.setUp, BlankGuards.tearDown, BlankGuards.promote
    TOOL = 'p.BACKLOG_TOOL = "tools/sync_backlog.py"\n'
    STEP10 = """
        p.dirty_tracked = lambda: ["notes.txt"]
        _a = iter(["notes.txt", "CH0001-TOOL-2612131600 a message"])
        p.ask = lambda q: next(_a)
        try:
            p.step10()
        except SystemExit as e:
            print("EXIT", e.code)
        print("CALLS", calls)
    """

    def assertStoppedAt(self, r, n):
        shown = self.promote(f'print("SHOWN", p.shown({n!r}))\n').stdout.split("SHOWN ", 1)[1].strip()
        self.assertIn(f"STOPPED at step {shown}:", r.stdout)

    def assertNoCrash(self, r):
        self.assertNotIn("Traceback", r.stderr, r.stderr)
        self.assertNotIn("FileNotFoundError", r.stdout + r.stderr)

    def test_step_10_skips_the_shipped_row_check(self):
        r = self.promote(textwrap.dedent(self.STEP10))
        self.assertNoCrash(r)
        self.assertIn("No docs/BACKLOG.md; Shipped-row check skipped.", r.stdout)
        self.assertIn("'commit', '-m', 'CH0001-TOOL-2612131600 a message'", r.stdout)

    def test_step_10_stops_when_a_configured_backlog_file_is_missing(self):
        r = self.promote(self.TOOL + textwrap.dedent(self.STEP10))
        self.assertNoCrash(r)
        self.assertIn("EXIT 1", r.stdout)
        self.assertStoppedAt(r, 10)
        self.assertIn("docs/BACKLOG.md is missing but sdlc.toml sets [backlog] tool "
                      "tools/sync_backlog.py", r.stdout)
        self.assertNotIn("'commit', '-m'", r.stdout)

    def test_step_12_cannot_tell_and_asks(self):
        r = self.promote(textwrap.dedent("""
            print("DECISION", p.deploy_decision())
            p.yes = lambda q: (print("ASKED", q), False)[1]
            print("STEP12", p.step12())
        """))
        self.assertNoCrash(r)
        self.assertIn("DECISION (None, 'no docs/BACKLOG.md names the production commit')", r.stdout)
        self.assertIn("ASKED   Deploy to production?", r.stdout)
        self.assertIn("STEP12 skipped", r.stdout)

    def test_step_12_stops_when_a_configured_backlog_file_is_missing(self):
        r = self.promote(self.TOOL + "p.deploy_decision()\n")
        self.assertNoCrash(r)
        self.assertEqual(r.returncode, 1)
        self.assertStoppedAt(r, 12)
        self.assertIn("docs/BACKLOG.md is missing but sdlc.toml sets [backlog] tool", r.stdout)

    def test_step_16b_skips_when_nothing_changed(self):
        for deployed in ("deployed", "skipped"):
            r = self.promote(f'p.step16b("{deployed}")\nprint("CALLS", calls)\n')
            self.assertNoCrash(r)
            self.assertEqual(r.returncode, 0, deployed)
            self.assertIn("No docs/BACKLOG.md: header, Shipped-row hash and Inbox skipped.", r.stdout)
            self.assertIn("already done (no docs/BACKLOG.md and no migration changed state)", r.stdout)
            self.assertIn("CALLS []", r.stdout)

    def test_step_16b_still_records_migration_state(self):
        r = self.promote(textwrap.dedent("""
            p.step16b("deployed", [{"file": "supabase/migrations/20261213_x.sql"}])
            print("CALLS", calls)
        """))
        self.assertNoCrash(r)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertTrue((self.root / "docs" / ".migrations-pending.json").exists())
        self.assertIn("['git', 'add', '--', 'docs/.migrations-pending.json']", r.stdout)
        self.assertIn("'commit', '-m', 'Record migration state; migration written, runs later: "
                      "20261213_x.sql'", r.stdout)

    def test_step_16b_stops_when_a_configured_backlog_file_is_missing(self):
        r = self.promote(self.TOOL + 'p.step16b("deployed")\nprint("CALLS", calls)\n')
        self.assertNoCrash(r)
        self.assertEqual(r.returncode, 1)
        self.assertStoppedAt(r, "16b")
        self.assertIn("docs/BACKLOG.md is missing but sdlc.toml sets [backlog] tool", r.stdout)
        self.assertNotIn("CALLS", r.stdout)

    def test_step_16b_without_a_backlog_checks_branch_and_tree_before_writing(self):
        migration = '[{"file": "supabase/migrations/20261213_x.sql"}]'
        for stub, why in (('p.branch = lambda: "dev"', "expected to be on main after the merge"),
                          ('p.dirty_tracked = lambda: ["app/version.js"]', "the tree is not clean on main")):
            r = self.promote(f'{stub}\np.step16b("deployed", {migration})\nprint("CALLS", calls)\n')
            self.assertNoCrash(r)
            self.assertEqual(r.returncode, 1, stub)
            self.assertStoppedAt(r, "16b")
            self.assertIn(why, r.stdout)
            self.assertFalse((self.root / "docs" / ".migrations-pending.json").exists(), stub)

    def handoff_with_followups(self):
        (self.root / ".claude").mkdir(exist_ok=True)
        (self.root / ".claude" / "handoff.last.json").write_text(
            '{"ticket": "CH0001-TOOL-2612131600", "followups": '
            '[{"type": "DF", "area": "UI", "item": "a follow-up item"}]}')

    def test_step_16b_prints_this_promotes_follow_ups_as_not_filed(self):
        self.handoff_with_followups()
        r = self.promote(textwrap.dedent("""
            p.promoted_tickets = lambda: {"CH0001-TOOL-2612131600"}
            p.step16b("skipped")
        """))
        self.assertNoCrash(r)
        self.assertIn("No docs/BACKLOG.md; these follow-ups of CH0001-TOOL-2612131600 were NOT filed:", r.stdout)
        self.assertIn("    DF UI a follow-up item", r.stdout)

    def test_step_16b_prints_follow_ups_when_it_cannot_tell_the_promote(self):
        # No origin/main (the fixture has no remote): printed, with the reason.
        self.handoff_with_followups()
        r = self.promote('p.step16b("skipped")\n')
        self.assertNoCrash(r)
        self.assertIn("these follow-ups of CH0001-TOOL-2612131600 were NOT filed (no origin/main, "
                      "so they may be from an earlier promote):", r.stdout)
        self.assertIn("    DF UI a follow-up item", r.stdout)

    def test_promoted_tickets_reads_this_promotes_subjects_from_git(self):
        # The real lookup, not a stub: no origin/main reads as no ticket; with
        # origin/main at the fixture commit, main's newer subjects are read.
        r = self.promote('print("NONE", p.promoted_tickets())\n')
        self.assertIn("NONE None", r.stdout, r.stderr)
        g = ["git", "-C", str(self.root), "-c", "user.email=kit@test", "-c", "user.name=kit"]
        subprocess.run([*g, "update-ref", "refs/remotes/origin/main", "main"], check=True)
        subprocess.run([*g, "switch", "-q", "main"], check=True)
        for subject in ("CH0001-TOOL-2612131600 a change", "Record migration state"):
            subprocess.run([*g, "commit", "-q", "--allow-empty", "-m", subject], check=True)
        r = self.promote('print("SOME", sorted(p.promoted_tickets()))\n')
        self.assertIn("SOME ['CH0001-TOOL-2612131600']", r.stdout, r.stderr)

    def test_step_16b_ignores_an_older_handoffs_follow_ups(self):
        self.handoff_with_followups()
        r = self.promote(textwrap.dedent("""
            p.promoted_tickets = lambda: {"CH0002-TOOL-2612131700"}
            p.step16b("skipped")
        """))
        self.assertNoCrash(r)
        self.assertNotIn("NOT filed", r.stdout)


if __name__ == "__main__":
    unittest.main()
