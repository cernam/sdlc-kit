"""The supabase-netlify adapter's staging-guard check (CH0108 step 9).

Smart CRM's tools/test_check_staging_guards.py (23 cases) scans Smart CRM's own
seed scripts and static checks in cases 14 to 16, so it stays in smart-crm for
P2 (D7). These cases use its SQL samples, verbatim, and cover what P1 changed:
the folders come from sdlc.toml, and the adapter's check 8 runs it."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

KIT = Path(__file__).resolve().parent.parent
ADAPTER = KIT / "plugin" / "adapters" / "supabase-netlify"
ENGINE = KIT / "plugin" / "engine"
sys.path.insert(0, str(KIT / "tests"))
import staging_sql_samples as S  # noqa: E402
from fixture import make_project  # noqa: E402


class StagingGuards(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.root = make_project(self._t.name)
        self.cfg = self.root / "sdlc.toml"

    def tearDown(self):
        self._t.cleanup()

    def put(self, rel, text):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)

    def check(self):
        return subprocess.run([sys.executable, str(ADAPTER / "check_staging_guards.py")],
                              cwd=self.root, capture_output=True, text=True)

    def test_guarded_passes_and_unguarded_fails_in_the_default_folders(self):
        self.put("tests/ok.sql", S.GUARDED)
        r = self.check()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("OK: 1 staging-only script(s), each guarded.", r.stdout)
        self.put("supabase/seeds/bad.sql", S.NO_MARKER)
        r = self.check()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("UNGUARDED  supabase/seeds/bad.sql", r.stdout)

    def test_folders_come_from_the_config(self):
        self.put("db/fixtures/bad.sql", S.NO_MARKER)
        self.assertEqual(self.check().returncode, 0)        # not a configured folder yet
        self.cfg.write_text(self.cfg.read_text() + '\n[staging_guards]\ndirs = ["db/fixtures"]\ncontent_dirs = []\n')
        r = self.check()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("db/fixtures/bad.sql", r.stdout)

    def test_a_migration_in_a_content_folder_is_not_scanned(self):
        self.put("tools/migration_x.sql", S.MIGRATION)
        self.assertEqual(self.check().returncode, 0)

    def test_check_8_blocks_through_static_checks(self):
        s = self.cfg.read_text()
        self.cfg.write_text(s.replace('repo_folder = "demo"', 'repo_folder = "demo"\nadapter = "supabase-netlify"', 1)
                            + '\n[checks]\norder = ["no-env-in-source", "undeclared-props", "syntax", '
                              '"staging-guards", "governance", "step-numbers"]\n')
        self.put("tests/bad.sql", S.NO_MARKER)
        r = subprocess.run([sys.executable, str(ENGINE / "static_checks.py")], cwd=self.root,
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("staging-only SQL without the staging guard: tests/bad.sql", r.stdout)


class HealthCheck(unittest.TestCase):
    """The adapter's health check runs from sdlc.toml (CH0108 step 9). Its
    production URL here refuses at once, so no network is reached."""

    def test_runs_on_the_fixture_from_config(self):
        with tempfile.TemporaryDirectory() as t:
            root = make_project(t)
            cfg = root / "sdlc.toml"
            cfg.write_text(cfg.read_text().replace("[deploy]\n", '[deploy]\nproduction_url = "http://127.0.0.1:9"\n', 1)
                           + '\n[build.cdn_pins]\n"react@" = "18.3.1"\n')
            # A stand-in netlify CLI that fails (installed, not logged in); a
            # missing command is the next test (CH0121, sdlc-kit #16).
            import os
            fake = Path(t) / "bin"
            fake.mkdir()
            (fake / "netlify").write_text("#!/bin/sh\nexit 1\n")
            (fake / "netlify").chmod(0o755)
            env = dict(os.environ, PATH=f"{fake}:{os.environ['PATH']}")
            r = subprocess.run([sys.executable, str(ADAPTER / "health_check.py")], cwd=root,
                               capture_output=True, text=True, timeout=60, env=env)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("netlify CLI not available", r.stdout)
            out = r.stdout
            self.assertIn("Demo — Environment Health Check", out)
            self.assertIn("app/version.js holds no Supabase URL", out)
            self.assertIn("PRODUCTION (http://127.0.0.1:9)", out)
            self.assertIn("build.py not found", out)            # the project's build.py, not the kit's


    def test_a_missing_netlify_command_warns_instead_of_crashing(self):
        # CH0121 (sdlc-kit #16, D3): only git on PATH, so `netlify` is not
        # installed at all. On da2b265 this raised FileNotFoundError (R5).
        import os
        import shutil
        with tempfile.TemporaryDirectory() as t:
            root = make_project(t)
            cfg = root / "sdlc.toml"
            cfg.write_text(cfg.read_text().replace("[deploy]\n", '[deploy]\nproduction_url = "http://127.0.0.1:9"\n', 1)
                           + '\n[build.cdn_pins]\n"react@" = "18.3.1"\n')
            only = Path(t) / "only-git"
            only.mkdir()
            (only / "git").symlink_to(shutil.which("git"))
            env = dict(os.environ, PATH=str(only))
            r = subprocess.run([sys.executable, str(ADAPTER / "health_check.py")], cwd=root,
                               capture_output=True, text=True, timeout=60, env=env)
            self.assertNotIn("Traceback", r.stderr, r.stderr)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("netlify CLI not installed - skipped deploy history", r.stdout)
            self.assertNotIn("not available or not logged in", r.stdout)


if __name__ == "__main__":
    unittest.main()
