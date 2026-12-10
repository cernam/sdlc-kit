"""promote.py's config-driven parts on the fixture project (CH0108 step 8).

promote.py is interactive and Smart CRM's tools/test_promote.py (57 cases)
copies Smart CRM's own files, so that suite stays in smart-crm and runs against
the kit's promote.py at P2 (D7). At P1 the kit's read-only functions were also
compared with Smart CRM's original on a copy of the repo: 23 of 23 identical.
These cases cover what P1 changed: step numbers, commands and folders from
sdlc.toml."""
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
    sys.path.insert(0, {engine!r})
    import promote as p
    {body}
""")


class PromoteConfig(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.root = make_project(self._t.name)
        self.cfg = self.root / "sdlc.toml"

    def tearDown(self):
        self._t.cleanup()

    def probe(self, body):
        return subprocess.run([sys.executable, "-c", PROBE.format(engine=str(ENGINE), body=body)],
                              cwd=self.root, capture_output=True, text=True)

    def add(self, section, text):
        s = self.cfg.read_text()
        self.cfg.write_text(s.replace(f"[{section}]\n", f"[{section}]\n{text}\n", 1))

    def test_step_numbers_come_from_the_config(self):
        r = self.probe('print([p.shown(n) for n in (5, "9b", 10, "16c", 17)])')
        self.assertEqual(r.stdout.strip(), "[1, 2, 3, 10, 12]", r.stderr)

    def test_a_step_missing_from_the_config_stops_by_name(self):
        r = self.probe('p.shown("99z")')
        self.assertIn("step '99z' is not in sdlc.toml [promote] steps", r.stderr)

    def test_python3_commands_run_on_this_interpreter(self):
        self.add("deploy", 'prod_cmd = "python3 build.py --deploy"\nhealth_cmd = "./check.sh --quick"')
        r = self.probe('print(p.cmd("deploy.prod_cmd") == [sys.executable, "build.py", "--deploy"]);'
                       'print(p.cmd("deploy.health_cmd"))')
        self.assertEqual(r.stdout.splitlines(), ["True", "['./check.sh', '--quick']"], r.stderr)

    def test_an_empty_command_stops_naming_its_key(self):
        r = self.probe('p.cmd("deploy.prod_cmd")')
        self.assertIn("sdlc.toml has no deploy.prod_cmd", r.stderr)

    def test_source_folders_and_version_from_the_config(self):
        r = self.probe('print(p.SRC); print(p.version_in(p.read(p.APP))); print(p.src_changed())')
        self.assertEqual(r.stdout.splitlines(), ["app/", "0.1.0", "False"], r.stderr)
        (self.root / "app" / "main.js").write_text("changed\n")
        self.assertEqual(self.probe("print(p.src_changed())").stdout.strip(), "True")

    def test_scratch_folder_is_the_projects(self):
        r = self.probe("print(p.SCRATCH)")
        self.assertEqual(r.stdout.strip(), "~/demo-scratch")


if __name__ == "__main__":
    unittest.main()
