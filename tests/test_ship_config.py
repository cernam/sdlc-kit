"""ship.py's config-driven parts on the fixture project (CH0108 step 8).

Smart CRM's tools/test_ship.py (13 cases) builds its fixture from Smart CRM's
own tracked files and backlog, so it stays in smart-crm and runs against the
kit's ship.py at P2 (D7). These cases cover what P1 changed: the release
prefix, the version files and the backlog keys.
"""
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

PROBE = textwrap.dedent("""
    import sys
    sys.argv = ["ship.py"]
    sys.path.insert(0, {engine!r})
    import ship
    print("VERSION", ship.current_version())
    print("FILES", [str(p) for p in ship.VERSION_FILES])
    print("RX", ship.RELEASE_RX.pattern)
""")


# CH0116-TOOL-2612111131: ship.py now refuses a plan without a CHECKPOINTS block;
# this one quotes the fixture's own DEPLOY_CHECKLIST.md.
CHECKPOINTS = ("## CHECKPOINTS\n\n    CHECKPOINTS\n"
               "      DEPLOY_CHECKLIST.md:3   test - none\n        \"The step 5 words\"\n"
               "      DEPLOY_CHECKLIST.md:4   security - none\n        \"The step 9b words\"\n"
               "      DEPLOY_CHECKLIST.md:5   accessibility - none\n        \"The step 10 words\"\n\n")


class ShipConfig(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.root = make_project(self._t.name)
        self.cfg = self.root / "sdlc.toml"

    def tearDown(self):
        self._t.cleanup()

    def probe(self):
        return subprocess.run([sys.executable, "-c", PROBE.format(engine=str(ENGINE))],
                              cwd=self.root, capture_output=True, text=True)

    def test_version_read_with_the_projects_prefix(self):
        r = self.probe()
        self.assertIn("VERSION 0.1.0", r.stdout, r.stderr)
        self.assertIn("RX Demo\\ v", r.stdout)

    def test_also_in_adds_a_version_file(self):
        (self.root / "build.txt").write_text('VERSION = "Demo v0.1.0"\n')
        s = self.cfg.read_text()
        self.cfg.write_text(s.replace("[version]\n", "[version]\nalso_in = [\"build.txt\"]\n", 1))
        r = self.probe()
        self.assertIn("FILES ['app/version.js', 'build.txt']", r.stdout, r.stderr)

    def test_a_custom_prefix(self):
        v = self.root / "app" / "version.js"
        v.write_text(v.read_text().replace("Demo v0.1.0", "Release 2.3.4"))
        s = self.cfg.read_text()
        self.cfg.write_text(s.replace("[version]\n", "[version]\nprefix = \"Release \"\n", 1))
        self.assertIn("VERSION 2.3.4", self.probe().stdout)

    def test_no_backlog_configured_refuses_plainly(self):
        lead = "CH0001-TOOL-2612101300"
        plans = self.root / "docs" / "plans"
        plans.mkdir(parents=True)
        (plans / f"ticket-{lead}-plan.md").write_text(
            f"# {lead}\n\n" + CHECKPOINTS +
            f"## Commit subject\n\n{lead} a change\n\n"
            f"## Shipped rows\n\n- {lead} | a change\n\n## Follow-ups\n\nnone\n")
        r = subprocess.run([sys.executable, str(ENGINE / "ship.py"), lead],
                           cwd=self.root, capture_output=True, text=True)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("needs [backlog] tool and shipped_anchor", r.stdout)

    def test_anchor_without_a_blank_line_is_refused_at_load(self):
        s = self.cfg.read_text()
        self.cfg.write_text(s.replace("[version]\n", "[backlog]\nshipped_anchor = \"no blank\"\n\n[version]\n", 1))
        r = self.probe()
        self.assertIn("must contain a blank line", r.stderr)


if __name__ == "__main__":
    unittest.main()
