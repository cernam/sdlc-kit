"""A project that pins the kit inside itself (CH0115-TOOL-2612102100, sdlc-kit #27 and #28).

#28: a folder holding a `.git` file is another repo's checkout, so the folder
walks (check_governance's documents, pre_promote section 7) skip it.
#27: moving the pin changes the code of every allow-listed tool that runs the
kit, so section 13 flags it.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

KIT = Path(__file__).resolve().parent.parent
ENGINE = KIT / "plugin" / "engine"
sys.path.insert(0, str(KIT / "tests"))
sys.path.insert(0, str(ENGINE))
from fixture import make_project, git  # noqa: E402
import kitconfig  # noqa: E402

ID = ("-c", "user.email=kit@test", "-c", "user.name=kit")
ENV = {k: v for k, v in os.environ.items() if k != "CLAUDE_PROJECT_DIR"}


def run(script, root, *args):
    r = subprocess.run([sys.executable, str(script), *args], cwd=root, capture_output=True,
                       text=True, env=dict(ENV, PYTHONDONTWRITEBYTECODE="1"))
    return r.returncode, r.stdout + r.stderr


class OtherRepo(unittest.TestCase):
    def test_a_git_file_marks_another_repo_and_a_git_folder_does_not(self):
        with tempfile.TemporaryDirectory() as t:
            sub, clone, plain = (Path(t) / n for n in ("sub", "clone", "plain"))
            for d in (sub, clone / ".git", plain):
                d.mkdir(parents=True)
            (sub / ".git").write_text("gitdir: ../.git/modules/sub\n")
            self.assertTrue(kitconfig.other_repo(sub))
            self.assertFalse(kitconfig.other_repo(clone))
            self.assertFalse(kitconfig.other_repo(plain))


class Walks(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.root = make_project(self._t.name)
        self.vendored = self.root / "vendored"
        self.vendored.mkdir()
        (self.vendored / "NOTES.md").write_text("# not this project's document\n")
        (self.vendored / "apply_x.py").write_text("print('x')\n")

    def tearDown(self):
        self._t.cleanup()

    def test_governance_and_section_7_see_a_plain_folder(self):
        # the control: without the .git file both walks read the folder,
        # so the next test's silence is the skip and not a blind walk
        _, gov = run(ENGINE / "check_governance.py", self.root)
        self.assertIn("vendored/NOTES.md has no governance marker", gov)
        _, rep = run(ENGINE / "pre_promote.py", self.root)
        self.assertIn("vendored/apply_x.py  (apply script)", rep)

    def test_governance_and_section_7_skip_a_folder_holding_a_git_file(self):
        (self.vendored / ".git").write_text("gitdir: ../.git/modules/vendored\n")
        _, gov = run(ENGINE / "check_governance.py", self.root)
        self.assertNotIn("vendored/", gov)
        _, rep = run(ENGINE / "pre_promote.py", self.root)
        # section 7 only: this fake .git file names no real repo, so git itself
        # still lists the folder as untracked in section 4; a real submodule's is not
        sec7 = rep.split("7. Transient files still on disk", 1)[1].split("\n8. ", 1)[0]
        self.assertNotIn("vendored/", sec7)
        self.assertIn("ok    no apply scripts", sec7)


class PinMove(unittest.TestCase):
    """The kit copied into <project>/.sdlc-kit as its own repo and added as a
    gitlink, run from there, as a project that pins it runs it."""

    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.root = make_project(self._t.name)
        kit = self.root / ".sdlc-kit"
        shutil.copytree(KIT / "plugin", kit / "plugin", ignore=shutil.ignore_patterns("__pycache__"))
        git(kit, "init", "-q", "-b", "main")
        git(kit, *ID, "add", "-A")
        git(kit, *ID, "commit", "-q", "-m", "kit")
        (self.root / ".claude").mkdir()
        self.settings = self.root / ".claude" / "settings.json"
        self.settings.write_text(json.dumps({"permissions": {"allow": ["Bash(tools/restore_backup *)"]}}))
        with open(self.root / "sdlc.toml", "a") as f:
            f.write('\n[report]\nwrite_capable = ["tools/restore_backup"]\n')
        git(self.root, "switch", "-q", "main")
        git(self.root, *ID, "add", "-A")           # .sdlc-kit goes in as a gitlink
        git(self.root, *ID, "commit", "-q", "-m", "pin the kit")
        git(self.root, "switch", "-q", "dev")
        git(self.root, "merge", "-q", "--ff-only", "main")
        self.kit = kit
        self.pre_promote = kit / "plugin" / "engine" / "pre_promote.py"

    def tearDown(self):
        self._t.cleanup()

    def section_13(self):
        code, out = run(self.pre_promote, self.root)
        self.assertEqual(code, 0, out)
        return out.split("13. Claude Code permissions", 1)[1].split("\n14. ", 1)[0]

    def move_pin(self):
        git(self.kit, *ID, "commit", "-q", "--allow-empty", "-m", "a newer kit")
        return git(self.kit, "rev-parse", "--short=7", "HEAD").strip()

    def test_the_gitlink_is_what_the_test_set_up(self):
        self.assertTrue(git(self.root, "ls-files", "-s", "--", ".sdlc-kit").startswith("160000"))

    def test_no_move_no_flag(self):
        self.assertIn("ok    no change to Claude Code's permissions since main", self.section_13())

    def test_a_file_changed_inside_the_kit_is_not_a_pin_move(self):
        with open(self.kit / "plugin" / "engine" / "clean_backups", "a") as f:
            f.write("\n")
        self.assertIn("ok    no change to Claude Code's permissions since main", self.section_13())

    def test_a_moved_pin_is_flagged_with_both_commits(self):
        old = git(self.kit, "rev-parse", "--short=7", "HEAD").strip()
        new = self.move_pin()
        s = self.section_13()
        self.assertIn(f".sdlc-kit moved from {old} to {new} since main: it holds the code of "
                      "allow-listed tools that write files", s)
        self.assertNotIn("ok    no change", s)

    def test_a_moved_pin_with_no_write_capable_tool_allowed_is_not_flagged(self):
        self.settings.write_text(json.dumps({"permissions": {"allow": ["Bash(git status *)"]}}))
        git(self.root, *ID, "commit", "-q", "-am", "no writers allowed")
        git(self.root, "branch", "-f", "main", "dev")
        self.move_pin()
        self.assertNotIn("moved from", self.section_13())




class TemplatePinMove(PinMove):
    """sdlc-kit #30: the template's own allow list and write_capable, as a new project
    gets them, so section 13 can fire there. Read from template/, with kit_runner's
    default put in, so no render is needed."""

    def setUp(self):
        super().setUp()
        run_form = ".sdlc-kit/plugin/bin/sdlc"
        tpl = KIT / "template"
        self.settings.write_text((tpl / ".claude" / "settings.json").read_text())
        line = next(ln for ln in (tpl / "sdlc.toml.jinja").read_text().splitlines()
                    if ln.startswith("write_capable"))
        cfg = self.root / "sdlc.toml"
        s = cfg.read_text()
        cfg.write_text(s[:s.index("\n[report]")] + "\n[report]\n" + line.replace("{{ kit_runner }}", run_form) + "\n")
        git(self.root, *ID, "commit", "-q", "-am", "the template's permissions")
        git(self.root, "branch", "-f", "main", "dev")

    def test_the_template_names_a_writer_its_allow_list_allows(self):
        allow = json.loads(self.settings.read_text())["permissions"]["allow"]
        self.assertTrue(any(".sdlc-kit/plugin/bin/sdlc restore_backup" in a for a in allow))

    def test_a_moved_pin_with_no_write_capable_tool_allowed_is_not_flagged(self):
        cfg = self.root / "sdlc.toml"
        lines = cfg.read_text().splitlines(True)
        cfg.write_text("".join("write_capable = []\n" if ln.startswith("write_capable") else ln for ln in lines))
        git(self.root, *ID, "commit", "-q", "-am", "nothing write-capable")
        git(self.root, "branch", "-f", "main", "dev")
        self.move_pin()
        self.assertNotIn("moved from", self.section_13())


if __name__ == "__main__":
    unittest.main()
