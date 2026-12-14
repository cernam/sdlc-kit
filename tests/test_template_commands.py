"""The template names the kit's runner, not the old tools/ paths (CH0115-TOOL-2612102100,
sdlc-kit #21). A new project has no tools/ copy of any engine, so a typed command or
permission rule that names one is a command that cannot run, or a rule that guards
nothing. Skipped where uvx is not installed; CI installs it."""
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

KIT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KIT / "plugin" / "engine"))
import dispatch  # noqa: E402
import kitconfig  # noqa: E402

RUN = ".sdlc-kit/plugin/bin/sdlc"
ENGINES = "pre_promote|promote|run_tests|ship|static_checks|check_governance|check_names|check_receipt|" \
          "health_check|check_staging_guards|src_fingerprint"
OLD = re.compile(rf"python3 (\./)?(tools/)?({ENGINES})\.py|tools/(clean_backups|restore_backup)\b")
# the files a person or a tool runs commands from; the documents' prose and history are not checked
ACTIONABLE = ["sdlc.toml", ".claude/settings.json", "githooks/pre-push", "build.py", "DEPLOY_CHECKLIST.md",
              "docs/plans/TEMPLATE.md"]


@unittest.skipUnless(shutil.which("uvx"), "uvx is not installed")
class TemplateCommands(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._t = tempfile.TemporaryDirectory()
        cls.out = Path(cls._t.name) / "new-app"
        cls.r = subprocess.run(["uvx", "copier", "copy", "--defaults", "--quiet", "--vcs-ref", "HEAD",
                                "--data", "project_name=New App", "--data", "production_url=newapp.example",
                                "--data", "version_file=src/app.jsx",   # required since CH0122 (#17)
                                "--data", "owner=Pat Example",   # required since CH0122 (#17)
                                str(KIT), str(cls.out)], capture_output=True, text=True, timeout=300)
        cls.known = set(dispatch.commands(dispatch.ENGINE)) | set(dispatch.commands(dispatch.ADAPTERS / "supabase-netlify"))

    @classmethod
    def tearDownClass(cls):
        cls._t.cleanup()

    def test_rendered(self):
        self.assertEqual(self.r.returncode, 0, self.r.stderr[-2000:])

    def test_no_actionable_file_names_an_old_engine_path(self):
        # CH0116-TOOL-2612111131 (sdlc-kit #29, the owner's choice): settings.json's deny list is
        # left out. A deny line that names an old form cannot fail as a command; it only
        # denies more (`python3 */promote.py*` covers python3 .sdlc-kit/plugin/engine/promote.py).
        settings = (self.out / ".claude" / "settings.json").read_text().splitlines()
        start = next(i for i, ln in enumerate(settings) if ln.strip() == '"deny": [')
        end = next(i for i in range(start, len(settings)) if settings[i].strip().startswith("]"))
        for rel in ACTIONABLE:
            for n, line in enumerate((self.out / rel).read_text().splitlines(), 1):
                if rel == ".claude/settings.json" and start < n - 1 < end:
                    continue
                self.assertIsNone(OLD.search(line), f"{rel}:{n}: {line.strip()}")

    def test_every_runner_command_named_is_one_the_runner_knows(self):
        for rel in ACTIONABLE + ["CLAUDE.kit.md", "RUBRICS.md"]:
            for name in re.findall(rf"{re.escape(RUN)}\\?\"? (\w+)", (self.out / rel).read_text()):
                self.assertIn(name, self.known, f"{rel} names '{RUN} {name}'")

    def test_promote_is_denied_in_both_shapes_and_allowed_in_none(self):
        perms = json.loads((self.out / ".claude" / "settings.json").read_text())["permissions"]
        self.assertIn(f"Bash({RUN} promote*)", perms["deny"])
        self.assertIn(f"Bash(*/{RUN} promote*)", perms["deny"])
        # sdlc-kit #29: the python3 forms stay beside the runner's, as in Smart CRM
        self.assertIn("Bash(python3 promote.py*)", perms["deny"])
        self.assertIn("Bash(python3 */promote.py*)", perms["deny"])
        self.assertEqual([a for a in perms["allow"] if "promote" in a and "pre_promote" not in a], [])
        self.assertIn("Edit(/.sdlc-kit/**)", perms["ask"])
        # CH0117-TOOL-2612111131: sdlc.toml chooses the adapter and the project check files
        # that allow-listed commands run, so an edit to it is asked about
        self.assertIn("Edit(/sdlc.toml)", perms["ask"])

    def test_the_session_hook_runs_the_report_through_the_runner(self):
        hooks = json.loads((self.out / ".claude" / "settings.json").read_text())["hooks"]
        first = hooks["SessionStart"][0]["hooks"][0]["command"]
        self.assertEqual(first, f'"$CLAUDE_PROJECT_DIR/{RUN}" pre_promote --quiet')

    def test_the_config_commands_use_the_runner(self):
        text = (self.out / "sdlc.toml").read_text()
        self.assertIn(f'health_cmd = "{RUN} health_check"', text)
        self.assertIn(f'run_cmd = "{RUN} run_tests staging"', text)

    def test_build_py_fails_rather_than_skips_when_the_kit_is_missing(self):
        text = (self.out / "build.py").read_text()
        self.assertNotIn("skipping", text.split("def run_static_checks", 1)[1].split("\ndef ", 1)[0])
        self.assertNotIn("suite skipped", text)


if __name__ == "__main__":
    unittest.main()
