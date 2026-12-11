"""The apply-script template's undo (sdlc-kit #33, CH0116-TOOL-2612111131).

Loads plugin/skills/apply-script/template.py itself, fills its placeholders, and
stubs only what reaches outside the file (git, the project's tools, the report),
so main()'s own order of check, backup, write and undo is what runs. Once it has
written, any failure must leave the target as it was and no backup set behind,
whether a check fails, calls fail() without undo, or raises."""
import importlib.util
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

KIT = Path(__file__).resolve().parent.parent
TEMPLATE = KIT / "plugin" / "skills" / "apply-script" / "template.py"
BEFORE, AFTER = "alpha OLD omega\n", "alpha NEW omega\n"


class ApplyTemplate(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self._cwd = os.getcwd()
        os.chdir(self._t.name)
        Path("target.txt").write_text(BEFORE)
        spec = importlib.util.spec_from_file_location(f"apply_tpl_{id(self)}", TEMPLATE)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        m.TARGET, m.OLD, m.NEW, m.MUST_SURVIVE, m.TAG = Path("target.txt"), "OLD", "NEW", ["alpha"], "ch9999"
        for name in ("check_own_names", "retire_stale_handoff", "check_destination"):
            setattr(m, name, lambda: None)
        m.findings = lambda: {}
        self.static_ok = True
        m.run = self.fake_run
        self.gov_calls = []
        m.gov = self.gov
        self.gov_after = lambda: (0, 0)
        self.finished = []
        m.finish = lambda *a, **k: self.finished.append(a)
        self.m = m

    def tearDown(self):
        os.chdir(self._cwd)
        self._t.cleanup()

    def fake_run(self, *a):
        if "rev-parse" in a:
            return SimpleNamespace(returncode=0, stdout="dev\n", stderr="")
        if any(str(x).endswith("static_checks.py") for x in a):
            return SimpleNamespace(returncode=0 if self.static_ok else 1,
                                   stdout="PASSED" if self.static_ok else "FAILED", stderr="")
        return SimpleNamespace(returncode=0, stdout="same report", stderr="")

    def gov(self):
        self.gov_calls.append(1)
        return (0, 0) if len(self.gov_calls) == 1 else self.gov_after()

    def main_exits(self):
        with self.assertRaises(SystemExit) as cm:
            self.m.main()
        self.assertEqual(cm.exception.code, 1)

    def assert_untouched(self):
        self.assertEqual(Path("target.txt").read_text(), BEFORE)
        sets = list(Path(".claude/.backups").glob("ch9999-*")) if Path(".claude/.backups").exists() else []
        self.assertEqual(sets, [], "a backup set was left behind")
        self.assertEqual(self.finished, [])

    def test_success_writes_keeps_the_backup_and_finishes(self):
        self.m.main()
        self.assertEqual(Path("target.txt").read_text(), AFTER)
        self.assertEqual(len(list(Path(".claude/.backups").glob("ch9999-*"))), 1)
        self.assertEqual(len(self.finished), 1)

    def test_a_check_that_raises_after_the_write_restores_everything(self):
        def boom():
            raise RuntimeError("governance tool crashed")
        self.gov_after = boom
        self.main_exits()
        self.assert_untouched()

    def test_a_fail_without_undo_after_the_write_restores_everything(self):
        # gov()'s own "could not read the governance report" calls fail() with no undo
        self.gov_after = lambda: self.m.fail("could not read the governance report.")
        self.main_exits()
        self.assert_untouched()

    def test_a_failed_post_check_restores_everything(self):
        self.static_ok = False
        self.main_exits()
        self.assert_untouched()

    def test_a_refusal_before_the_write_leaves_no_backup(self):
        self.m.MUST_SURVIVE = ["not in the file"]
        self.main_exits()
        self.assert_untouched()


if __name__ == "__main__":
    unittest.main()
