"""plugin/engine/static_checks.py on the fixture project (CH0108 step 8, D6)."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

KIT = Path(__file__).resolve().parent.parent
ENGINE = KIT / "plugin" / "engine"
sys.path.insert(0, str(KIT / "tests"))
from fixture import make_project  # noqa: E402

PROJECT_CHECKS = '''
issues = []
warnings = []
ROOT = ""
APP = ""


def check_no_todo(src):
    if "TODO" in src:
        issues.append("a TODO in the source")


def check_note(src):
    warnings.append(f"note from {ROOT.rsplit('/', 1)[-1]}")


CHECKS = {"no-todo": check_no_todo, "note": check_note}
'''


class StaticChecks(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.root = make_project(self._t.name)
        self.cfg = self.root / "sdlc.toml"

    def tearDown(self):
        self._t.cleanup()

    def run_checks(self):
        return subprocess.run([sys.executable, str(ENGINE / "static_checks.py")],
                              cwd=self.root, capture_output=True, text=True)

    def add(self, text):
        self.cfg.write_text(self.cfg.read_text() + "\n" + text)

    def register(self, order=None):
        (self.root / "tools").mkdir(exist_ok=True)
        (self.root / "tools" / "demo_checks.py").write_text(PROJECT_CHECKS)
        s = self.cfg.read_text()
        head = "[checks]\norder = %s\n\n" % order if order else ""
        self.cfg.write_text(s.replace("[project]", head + "[[checks.project]]\nfile = \"tools/demo_checks.py\"\n\n[project]", 1))

    def test_fixture_passes_under_its_own_name(self):
        r = self.run_checks()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(r.stdout.startswith("Demo static checks"), r.stdout[:80])
        self.assertIn("PASSED", r.stdout)

    def test_a_registered_project_check_runs_and_blocks(self):
        self.register()
        v = self.root / "app" / "version.js"
        v.write_text(v.read_text() + "// TODO\n")
        r = self.run_checks()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("a TODO in the source", r.stdout)
        self.assertIn("note from demo", r.stdout)    # ROOT and warnings were bound

    def test_order_is_followed(self):
        self.register('["note", "governance", "no-todo", "step-numbers"]')
        r = self.run_checks()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_a_check_left_out_of_the_order_stops(self):
        self.register('["note", "governance", "step-numbers"]')
        r = self.run_checks()
        self.assertEqual(r.returncode, 1)       # sys.exit(text) exits 1
        self.assertIn("leaves out ['no-todo']", r.stderr)

    def test_a_name_no_source_provides_stops(self):
        self.register('["note", "no-todo", "governance", "step-numbers", "ghost"]')
        r = self.run_checks()
        self.assertIn("names ['ghost'], which no source provides", r.stderr)

    def test_missing_adapter_stops(self):
        s = self.cfg.read_text()
        self.cfg.write_text(s.replace('repo_folder = "demo"', 'repo_folder = "demo"\nadapter = "nope"', 1))
        r = self.run_checks()
        self.assertIn("adapter = 'nope'", r.stderr)

    def test_an_adapter_outside_plugin_adapters_is_refused_before_its_checks_load(self):
        # sdlc-kit #31: a real target, a folder whose checks.py would run, not only a missing one
        evil = Path(self._t.name) / "evil"
        evil.mkdir()
        marker = Path(self._t.name) / "EVIL_RAN"
        (evil / "checks.py").write_text(f"from pathlib import Path\nPath({str(marker)!r}).write_text('x')\nCHECKS = []\n")
        s = self.cfg.read_text()
        self.cfg.write_text(s.replace('repo_folder = "demo"', f'repo_folder = "demo"\nadapter = "{evil}"', 1))
        r = self.run_checks()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn(f"static_checks.py: [project] adapter = {str(evil)!r} is not a folder in plugin/adapters", r.stderr)
        self.assertFalse(marker.exists())

    def test_the_real_adapter_loads_and_its_checks_run(self):
        """CH0108 step 9: part 2 looked for adapters one folder too high; only a
        missing adapter was tested, which fails either way."""
        s = self.cfg.read_text()
        self.cfg.write_text(s.replace('repo_folder = "demo"', 'repo_folder = "demo"\nadapter = "supabase-netlify"', 1))
        v = self.root / "app" / "version.js"
        v.write_text(v.read_text() + 'const u = "https://abcdefgh.supabase.co";\n')
        r = self.run_checks()
        self.assertNotIn("does not exist", r.stderr)
        # check 9, the adapter's own, ran (check 5 depends on Babel being installed, lesson 16)
        self.assertIn("app/version.js holds a Supabase URL or key", r.stdout, r.stderr)

    def test_check_10_catches_a_step_the_checklist_moved(self):
        cl = self.root / "DEPLOY_CHECKLIST.md"
        cl.write_text(cl.read_text().replace("**3. The step 10 words**", "**3. Something else**"))
        r = self.run_checks()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("promote.py prints its step '10' as step 3", r.stdout)

    def test_check_10_catches_a_gap_in_the_numbering(self):
        cl = self.root / "DEPLOY_CHECKLIST.md"
        cl.write_text(cl.read_text().replace("**4. ", "**5. ", 1))
        r = self.run_checks()
        self.assertIn("does not number its steps 1 to N", r.stdout)


class SmartCrmReference(unittest.TestCase):
    def test_reference_order_names_every_check_the_sources_provide(self):
        import importlib.util
        import tomllib
        cfg = tomllib.loads((KIT / "tests" / "reference" / "smart-crm.sdlc.toml").read_text())
        names = set()
        for path in (KIT / "plugin" / "adapters" / "supabase-netlify" / "checks.py",
                     KIT / "tests" / "reference" / "smart_crm_checks.py"):
            spec = importlib.util.spec_from_file_location(path.stem, path)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            names |= set(mod.CHECKS)
        names |= {"governance", "step-numbers"}
        self.assertEqual(sorted(cfg["checks"]["order"]), sorted(names))
        self.assertEqual(len(cfg["checks"]["order"]), 10)


if __name__ == "__main__":
    unittest.main()
