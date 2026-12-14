"""The template's build.py records the draft's fingerprint through the kit's runner
(CH0115-TOOL-2612102100, sdlc-kit #22): it imports nothing from the kit, so it runs on
whatever python3 the project has, below 3.11 included, and records the same fingerprint
promote.py step 6 computes. Skipped where uvx or a system python3 is missing; CI has both."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

KIT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KIT / "plugin" / "engine"))
import src_fingerprint  # noqa: E402

SYSTEM_PY = shutil.which("python3", path="/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin")


@unittest.skipUnless(shutil.which("uvx") and shutil.which("uv") and SYSTEM_PY, "needs uvx, uv and a system python3")
class TemplateFingerprint(unittest.TestCase):
    def test_record_draft_runs_on_the_system_python3_and_matches_the_engine(self):
        with tempfile.TemporaryDirectory() as t:
            out = Path(t) / "new-app"
            r = subprocess.run(["uvx", "copier", "copy", "--defaults", "--quiet", "--vcs-ref", "HEAD",
                                "--data", "project_name=New App", "--data", "production_url=newapp.example",
                                "--data", "version_file=src/app.jsx",   # required since CH0122 (#17)
                                "--data", "owner=Pat Example",   # required since CH0122 (#17)
                                str(KIT), str(out)], capture_output=True, text=True, timeout=300)
            self.assertEqual(r.returncode, 0, r.stderr[-2000:])
            self.assertNotIn("src_fingerprint import", (out / "build.py").read_text())
            (out / "src").mkdir(exist_ok=True)
            (out / "src" / "app.jsx").write_text('const APP_RELEASE = "New App v0.1.0";\nconst x = 1;\n')
            shutil.copytree(KIT / "plugin", out / ".sdlc-kit" / "plugin", ignore=shutil.ignore_patterns("__pycache__"))
            subprocess.run(["git", "init", "-q"], cwd=out, check=True)
            py = subprocess.run([SYSTEM_PY, "-c", "import sys; print(sys.version.split()[0])"],
                                capture_output=True, text=True).stdout.strip()
            r = subprocess.run([SYSTEM_PY, "-c", "import build; build.record_draft('https://draft.example')"],
                               cwd=out, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, f"python3 {py}: {r.stdout}{r.stderr}")
            rec = json.loads((out / ".last_draft.json").read_text())
            self.assertEqual(rec["src_fingerprint"], src_fingerprint.fingerprint(out), f"python3 {py}")


if __name__ == "__main__":
    unittest.main()
