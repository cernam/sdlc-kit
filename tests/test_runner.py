"""plugin/bin/sdlc and dispatch.py, the kit's runner (CH0115-TOOL-2612102100, sdlc-kit #21 and #27).

Run for real: sh, then uv, then dispatch.py, then the engine. Needs uv on PATH,
as the kit's own tests do (GitHub Actions installs it)."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

KIT = Path(__file__).resolve().parent.parent
RUNNER = KIT / "plugin" / "bin" / "sdlc"
sys.path.insert(0, str(KIT / "tests"))
from fixture import make_project, git  # noqa: E402

ID = ("-c", "user.email=kit@test", "-c", "user.name=kit")
ENV = {k: v for k, v in os.environ.items() if k != "CLAUDE_PROJECT_DIR"}


def sdlc(runner, *args, cwd, **env):
    r = subprocess.run([str(runner), *args], cwd=cwd, capture_output=True, text=True,
                       env=dict(ENV, **env))
    return r.returncode, r.stdout + r.stderr


@unittest.skipUnless(shutil.which("uv"), "uv not on PATH")
class Runner(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.tmp = Path(self._t.name)
        self.project = make_project(self.tmp)            # tmp/demo, a project with no kit inside
        self.other = make_project(self.tmp, "other")     # a second project, to point CLAUDE_PROJECT_DIR at

    def tearDown(self):
        self._t.cleanup()

    def pinned(self):
        """tmp/pinned: a project with this kit's plugin as its .sdlc-kit submodule."""
        src = self.tmp / "kit-src"
        shutil.copytree(KIT / "plugin", src / "plugin", ignore=shutil.ignore_patterns("__pycache__"))
        git(src, "init", "-q", "-b", "main")
        git(src, *ID, "add", "-A")
        git(src, *ID, "commit", "-q", "-m", "kit")
        root = make_project(self.tmp, "pinned")
        git(root, *ID, "-c", "protocol.file.allow=always", "submodule", "add", "-q", str(src), ".sdlc-kit")
        git(root, *ID, "commit", "-q", "-m", "pin the kit")
        return root, root / ".sdlc-kit" / "plugin" / "bin" / "sdlc"

    def test_no_command_and_an_unknown_one_list_the_commands_and_exit_2(self):
        for args in ((), ("nosuchcommand",)):
            code, out = sdlc(RUNNER, *args, cwd=self.project)
            self.assertEqual(code, 2, out)
            self.assertIn("usage: sdlc <command> [args]", out)
            for name in ("pre_promote", "promote", "ship", "clean_backups", "src_fingerprint"):
                self.assertIn(name, out.split("engine:", 1)[1].splitlines()[0].split())
            for name in ("kitconfig", "dispatch"):
                self.assertNotIn(name, out.split("engine:", 1)[1])
        self.assertIn("no command 'nosuchcommand'", out)

    def test_arguments_and_the_exit_code_pass_through(self):
        code, out = sdlc(RUNNER, "clean_backups", "x", cwd=self.project)
        self.assertEqual(code, 2, out)
        self.assertIn("takes no arguments", out)

    def test_without_a_superproject_the_project_is_the_current_folder(self):
        code, out = sdlc(RUNNER, "clean_backups", "x", cwd=self.project)
        self.assertIn(f"clean_backups: {self.project}", out)

    def test_as_a_submodule_the_project_is_the_one_holding_the_kit(self):
        root, runner = self.pinned()
        for cwd, env in ((root, {}), (self.tmp, {}),
                         (root, {"CLAUDE_PROJECT_DIR": str(self.other)}),
                         (self.other, {"CLAUDE_PROJECT_DIR": str(self.other)})):
            code, out = sdlc(runner, "clean_backups", "x", cwd=cwd, **env)
            self.assertIn(f"clean_backups: {root.resolve()}", out, (cwd, env))

    def test_a_stray_uv_config_does_not_change_the_run(self):
        (self.project / "uv.toml").write_text('python-preference = "only-system"\n')
        code, out = sdlc(RUNNER, "clean_backups", "x", cwd=self.project)
        self.assertEqual(code, 2, out)
        self.assertIn(f"clean_backups: {self.project}", out)

    def test_no_uv_anywhere_stops_with_one_line_and_exit_1(self):
        if any(os.path.exists(p) for p in ("/opt/homebrew/bin/uv",)):
            self.skipTest("this machine has the fallback uv")
        r = subprocess.run([str(RUNNER), "clean_backups", "x"], cwd=self.project, capture_output=True, text=True,
                           env={"PATH": "/usr/bin:/bin", "HOME": str(self.tmp)})
        self.assertEqual((r.returncode, r.stderr.strip()), (1, "sdlc: uv not found: brew install uv"))

    def test_the_runner_is_posix_sh(self):
        for shell in (["dash", "-n"], ["bash", "--posix", "-n"], ["sh", "-n"]):
            if shutil.which(shell[0]):
                r = subprocess.run([*shell, str(RUNNER)], capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, (shell, r.stderr))


if __name__ == "__main__":
    unittest.main()
