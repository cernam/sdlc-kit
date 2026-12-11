"""kitconfig.command() and [project.commands] (CH0115-TOOL-2612102100, sdlc-kit #21).

A message that tells the reader to run a kit command prints the command as the
project types it: its [project.commands] entry, else the kit's runner."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

KIT = Path(__file__).resolve().parent.parent
ENGINE = KIT / "plugin" / "engine"
sys.path.insert(0, str(KIT / "tests"))
sys.path.insert(0, str(ENGINE))
from fixture import make_project  # noqa: E402
import kitconfig  # noqa: E402

ENV = {k: v for k, v in os.environ.items() if k != "CLAUDE_PROJECT_DIR"}


class Command(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.root = make_project(self._t.name)

    def tearDown(self):
        self._t.cleanup()

    def table(self, text):
        with open(self.root / "sdlc.toml", "a") as f:
            f.write("\n[project.commands]\n" + text)

    def test_a_name_left_out_is_the_runner_and_the_name(self):
        cfg = kitconfig.load(self.root)
        self.assertEqual(kitconfig.command("ship", cfg), f"{KIT / 'plugin' / 'bin' / 'sdlc'} ship")

    def test_the_runner_is_relative_when_the_kit_sits_in_the_project(self):
        self.assertEqual(kitconfig.runner(KIT), "plugin/bin/sdlc")
        self.assertEqual(kitconfig.runner(self.root), str(KIT / "plugin" / "bin" / "sdlc"))

    def test_the_projects_entry_wins(self):
        self.table('ship = "python3 tools/ship.py"\n')
        cfg = kitconfig.load(self.root)
        self.assertEqual(kitconfig.command("ship", cfg), "python3 tools/ship.py")
        self.assertTrue(kitconfig.command("promote", cfg).endswith("/plugin/bin/sdlc promote"))

    def test_an_empty_entry_stops_the_load_by_name(self):
        self.table('ship = " "\n')
        with self.assertRaises(kitconfig.KitConfigError) as e:
            kitconfig.load(self.root)
        self.assertIn("[project] commands: ship must be a non-empty text", str(e.exception))

    def run_engine(self, name, *args):
        r = subprocess.run([sys.executable, str(ENGINE / name), *args], cwd=self.root,
                           capture_output=True, text=True, env=ENV)
        return r.stdout + r.stderr

    def test_messages_print_the_projects_command(self):
        self.table('clean_backups = "tools/clean_backups"\ncheck_receipt = "python3 tools/check_receipt.py"\n'
                   'check_names = "python3 tools/check_names.py"\n')
        self.assertIn("run it as: tools/clean_backups", self.run_engine("clean_backups", "x"))
        self.assertIn("usage: python3 tools/check_receipt.py <ticket>", self.run_engine("check_receipt.py"))
        self.assertIn("usage: python3 tools/check_names.py <file.py>", self.run_engine("check_names.py"))

    def test_messages_print_the_runner_without_an_entry(self):
        run = KIT / "plugin" / "bin" / "sdlc"
        self.assertIn(f"run it as: {run} clean_backups", self.run_engine("clean_backups", "x"))
        self.assertIn(f"usage: {run} check_receipt <ticket>", self.run_engine("check_receipt.py"))


if __name__ == "__main__":
    unittest.main()
