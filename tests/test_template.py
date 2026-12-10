"""The Copier template (CH0108 step 10, acceptance 5): `uvx copier copy` of the
kit writes a project whose sdlc.toml the engine loads. Skipped where uvx is
not installed; CI installs it."""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

KIT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KIT / "plugin" / "engine"))
import kitconfig  # noqa: E402

EXPECTED = [".copier-answers.yml", ".python-version", "sdlc.toml", "CLAUDE.kit.md", "DEPLOY_CHECKLIST.md",
            "SDLC.md", "RUBRICS.md", ".claude/settings.json", ".claude/lessons.md", "githooks/pre-push",
            "githooks/install-hooks.sh", "build.py", "PROJECT_BRIEF.md", "ARCHITECTURE.md",
            "docs/plans/TEMPLATE.md", "docs/decisions/0000-template.md", "docs/.governance-baseline.json"]


@unittest.skipUnless(shutil.which("uvx"), "uvx is not installed")
class Template(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._t = tempfile.TemporaryDirectory()
        cls.out = Path(cls._t.name) / "new-app"
        cls.r = subprocess.run(["uvx", "copier", "copy", "--defaults", "--quiet",
                                "--data", "project_name=New App", "--data", "production_url=newapp.example",
                                str(KIT), str(cls.out)], capture_output=True, text=True, timeout=300)

    @classmethod
    def tearDownClass(cls):
        cls._t.cleanup()

    def test_copy_succeeds_and_writes_every_file(self):
        self.assertEqual(self.r.returncode, 0, self.r.stderr[-2000:])
        missing = [f for f in EXPECTED if not (self.out / f).is_file()]
        self.assertEqual(missing, [])

    def test_nothing_is_left_unrendered(self):
        left = [str(p.relative_to(self.out)) for p in self.out.rglob("*")
                if p.is_file() and ("{{" in p.read_text(errors="replace") or p.suffix == ".jinja")]
        self.assertEqual(left, [])

    def test_the_engine_loads_the_new_projects_config(self):
        cfg = kitconfig.load(self.out)
        self.assertEqual((cfg["project.name"], cfg["project.repo_folder"], cfg["deploy.production_url"]),
                         ("New App", "new-app", "newapp.example"))
        self.assertEqual(len(cfg["promote.steps"]), 12)

    def test_the_checklist_agrees_with_the_step_list(self):
        # check 10, run on the new project: the template's checklist and sdlc.toml agree
        subprocess.run(["git", "init", "-q", str(self.out)], check=True)
        sys.path.insert(0, str(KIT / "plugin" / "engine"))
        r = subprocess.run([sys.executable, "-c",
                            "import sys; sys.path.insert(0, %r); import static_checks as s; "
                            "s.check_step_numbers(''); print('ISSUES', s.issues)" % str(KIT / "plugin" / "engine")],
                           cwd=self.out, capture_output=True, text=True)
        self.assertIn("ISSUES []", r.stdout, r.stderr)

    def test_the_answers_name_the_new_project(self):
        a = (self.out / ".copier-answers.yml").read_text()
        self.assertIn("project_name: New App", a)
        self.assertIn("adapter: supabase-netlify", a)


if __name__ == "__main__":
    unittest.main()
