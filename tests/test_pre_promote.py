"""pre_promote.py on the fixture project (CH0108 step 8). Its output for Smart
CRM is compared line for line with Smart CRM's own at step 14 (D19)."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

KIT = Path(__file__).resolve().parent.parent
ENGINE = KIT / "plugin" / "engine"
sys.path.insert(0, str(KIT / "tests"))
from fixture import make_project  # noqa: E402


class PrePromote(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.root = make_project(self._t.name)
        self.cfg = self.root / "sdlc.toml"

    def tearDown(self):
        self._t.cleanup()

    def report(self, *args):
        r = subprocess.run([sys.executable, str(ENGINE / "pre_promote.py"), *args],
                           cwd=self.root, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)   # reports only, always 0
        return r.stdout

    def findings(self):
        line = next(l for l in self.report("--quiet", "--json").splitlines()
                    if l.startswith("FINDINGS_JSON "))
        return json.loads(line[len("FINDINGS_JSON "):])

    def test_fixture_report_runs_every_section_under_its_name(self):
        out = self.report()
        self.assertTrue(out.startswith("Demo - pre-promote state report"), out[:80])
        for n in (1, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14):
            self.assertIn(f"\n{n}. ", out)
        self.assertIn("no [backlog] tool in sdlc.toml; drift, index and ID checks skipped", out)
        self.assertIn("no design baseline in sdlc.toml", out)
        self.assertIn("ok    v0.1.0", out)

    def test_section_5_contradictions_come_from_config(self):
        (self.root / "NOTES.md").write_text("The widget has no close button.\n")
        self.cfg.write_text(self.cfg.read_text() + '''
[[report.contradictions]]
probe_file = "app/main.js"
probe_pattern = "greet"
doc = "NOTES.md"
forbid = "has no close button"
why = "the close button shipped"
cite = "NOTES.md vs app/main.js"
''')
        f = [x for x in self.findings() if x["section"] == "5"]
        self.assertEqual(len(f), 1, f)
        self.assertIn("NOTES.md still says", f[0]["msg"])

    def test_section_8_compares_every_version_file(self):
        (self.root / "build.txt").write_text('# Demo v0.0.9\n')
        s = self.cfg.read_text()
        self.cfg.write_text(s.replace("[version]\n", '[version]\nalso_in = ["build.txt"]\n', 1))
        out = self.report()
        self.assertIn("  app/version.js: ['0.1.0']", out)
        self.assertIn("  build.txt:      ['0.0.9']", out)       # padded to line up
        f = [x for x in self.findings() if x["section"] == "8"]
        self.assertEqual(f[0]["msg"], "app/version.js says v0.1.0, build.txt header says v0.0.9")

    def test_section_10_names_the_configured_scope(self):
        (self.root / "app" / "main.js").write_text("changed\n")
        f = [x for x in self.findings() if x["section"] == "10"]
        self.assertEqual(f[0]["msg"], "files changed under app/ or tests/ but .receipts/ holds no receipt")

    def test_section_4_honours_the_configured_allow_absent(self):
        out = self.report()
        self.assertIn("(0 ALLOW_ABSENT entries honoured)", out)


if __name__ == "__main__":
    unittest.main()
