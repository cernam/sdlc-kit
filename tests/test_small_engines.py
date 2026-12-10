"""src_fingerprint.py and check_receipt.py on the fixture project (CH0108 step 8)."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

KIT = Path(__file__).resolve().parent.parent
ENGINE = KIT / "plugin" / "engine"
sys.path.insert(0, str(ENGINE))
sys.path.insert(0, str(KIT / "tests"))
import kitconfig  # noqa: E402
from fixture import make_project  # noqa: E402
from src_fingerprint import fingerprint  # noqa: E402


class Fingerprint(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.root = make_project(self._t.name)

    def tearDown(self):
        self._t.cleanup()

    def test_release_line_change_is_ignored(self):
        before = fingerprint(self.root)
        v = self.root / "app" / "version.js"
        v.write_text(v.read_text().replace("v0.1.0", "v0.1.1"))
        self.assertEqual(fingerprint(self.root), before)

    def test_source_change_is_seen(self):
        before = fingerprint(self.root)
        (self.root / "app" / "main.js").write_text("export const x = 1;\n")
        self.assertNotEqual(fingerprint(self.root), before)

    def test_folders_outside_the_config_are_ignored(self):
        before = fingerprint(self.root)
        (self.root / "README.md").write_text("changed\n")
        self.assertEqual(fingerprint(self.root), before)


class Receipt(unittest.TestCase):
    def run_check(self, root, *args):
        return subprocess.run([sys.executable, str(ENGINE / "check_receipt.py"), *args],
                              cwd=root, capture_output=True, text=True)

    def test_nothing_changed_needs_no_receipt(self):
        with tempfile.TemporaryDirectory() as t:
            root = make_project(t)
            r = self.run_check(root, "CH0001")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_change_in_scope_without_receipt_fails(self):
        with tempfile.TemporaryDirectory() as t:
            root = make_project(t)
            (root / "app" / "main.js").write_text("export const greet = 1;\n")
            r = self.run_check(root, "CH0001")
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)

    def test_outside_a_project_stops_plainly(self):
        with tempfile.TemporaryDirectory() as t:
            r = self.run_check(t, "CH0001")
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("check_receipt.py:", r.stderr)


class Governance(unittest.TestCase):
    def test_runs_on_the_fixture_with_the_projects_name(self):
        with tempfile.TemporaryDirectory() as t:
            root = make_project(t)
            r = subprocess.run([sys.executable, str(ENGINE / "check_governance.py")],
                               cwd=root, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertTrue(r.stdout.startswith("Demo — governing document integrity"), r.stdout[:200])

    def test_allow_absent_comes_from_config(self):
        with tempfile.TemporaryDirectory() as t:
            root = make_project(t)
            (root / "NOTES.md").write_text("<!-- governance: layer=5 role=STANDARD enforcer=none -->\n"
                                           "See `gone/away.txt`.\n")
            run = lambda: subprocess.run([sys.executable, str(ENGINE / "check_governance.py")],
                                         cwd=root, capture_output=True, text=True).stdout
            self.assertIn("gone/away.txt", run())
            cfg = root / "sdlc.toml"
            cfg.write_text(cfg.read_text() + '\n[governance.allow_absent]\n"gone/away.txt" = "removed on purpose"\n')
            self.assertNotIn("gone/away.txt", run())


class Reference(unittest.TestCase):
    def test_smart_crm_reference_config_loads(self):
        with tempfile.TemporaryDirectory() as t:
            (Path(t) / "sdlc.toml").write_text(
                (KIT / "tests" / "reference" / "smart-crm.sdlc.toml").read_text())
            cfg = kitconfig.load(t)
            self.assertEqual(cfg["version.file"], "src/app.jsx")


if __name__ == "__main__":
    unittest.main()
