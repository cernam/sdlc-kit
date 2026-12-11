"""run_tests.py on the fixture project (CH0108 step 8): the wrapper is the
kit's, the staging cleanup and rate-limit note are the adapter's. Playwright
itself is not run here (no app, no browser)."""
import json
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
    sys.argv = ["run_tests.py"]
    sys.path.insert(0, {engine!r})
    import run_tests as rt
    print("HOOKS", rt.HOOKS is not None)
    print("TESTS_DIR", rt.TESTS_DIR.relative_to(rt.ROOT))
    if rt.HOOKS:
        print("NOTE", rt.HOOKS.RATE_LIMIT_NOTE[:24])
        rt.HOOKS.cleanup_e2e_accounts({{}})
    rt.write_run_marker("staging", "https://draft.example", 0)
    print("MARKER", rt.RUN_RECORD.read_text())
""")


class RunTests(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.root = make_project(self._t.name)

    def tearDown(self):
        self._t.cleanup()

    def probe(self):
        return subprocess.run([sys.executable, "-c", PROBE.format(engine=str(ENGINE))],
                              cwd=self.root, capture_output=True, text=True)

    def cli(self, *args):
        return subprocess.run([sys.executable, str(ENGINE / "run_tests.py"), *args],
                              cwd=self.root, capture_output=True, text=True)

    def test_no_adapter_no_hooks_and_the_marker_lands_in_the_suite_folder(self):
        r = self.probe()
        self.assertIn("HOOKS False", r.stdout, r.stderr)
        self.assertIn("TESTS_DIR tests", r.stdout)
        marker = json.loads(r.stdout.split("MARKER ", 1)[1])
        self.assertEqual((marker["target"], marker["suite"], marker["returncode"]), ("staging", "full", 0))
        self.assertTrue((self.root / "tests" / "test-results" / "run_tests.json").is_file())

    def test_an_adapter_outside_plugin_adapters_is_refused_before_its_hooks_load(self):
        # sdlc-kit #31: a real target, a folder whose run_tests_hooks.py would run
        evil = Path(self._t.name) / "evil"
        evil.mkdir()
        marker = Path(self._t.name) / "EVIL_RAN"
        (evil / "run_tests_hooks.py").write_text(f"from pathlib import Path\nPath({str(marker)!r}).write_text('x')\n")
        cfg = self.root / "sdlc.toml"
        cfg.write_text(cfg.read_text().replace('repo_folder = "demo"', f'repo_folder = "demo"\nadapter = "{evil}"', 1))
        r = self.probe()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn(f"run_tests.py: [project] adapter = {str(evil)!r} is not a folder in plugin/adapters", r.stderr)
        self.assertFalse(marker.exists())

    def test_supabase_adapter_hooks_load_and_skip_cleanup_without_env_local(self):
        cfg = self.root / "sdlc.toml"
        cfg.write_text(cfg.read_text().replace('repo_folder = "demo"', 'repo_folder = "demo"\nadapter = "supabase-netlify"', 1))
        r = self.probe()
        self.assertIn("HOOKS True", r.stdout, r.stderr)
        self.assertIn("NOTE Supabase staging 'Rate", r.stdout)
        self.assertIn("cleanup skipped: env.local.json not found", r.stdout)

    def test_usage_and_the_production_rules_are_unchanged(self):
        self.assertEqual(self.cli().returncode, 2)
        r = self.cli("production", "https://x.example", "--workers", "2")
        self.assertEqual(r.returncode, 2)
        self.assertIn("--workers is not allowed for production", r.stdout)
        r = self.cli("staging", "--workers", "0")
        self.assertIn("--workers needs a whole number", r.stdout)

    def test_no_url_names_the_env_file(self):
        r = self.cli("staging")
        self.assertEqual(r.returncode, 2)
        self.assertIn("in tests/.env or pass a URL", r.stdout)


if __name__ == "__main__":
    unittest.main()
