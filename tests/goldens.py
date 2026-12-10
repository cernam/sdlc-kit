"""What the fixture goldens hold (CH0108 D19): each function runs an engine on
a fresh copy of the fixture project and returns the text the golden compares."""
import subprocess
import sys
import tempfile
from pathlib import Path

KIT = Path(__file__).resolve().parent.parent
ENGINE = KIT / "plugin" / "engine"
GOLDEN = KIT / "tests" / "golden"
sys.path.insert(0, str(KIT / "tests"))
from fixture import make_project  # noqa: E402


def _run(root, code):
    r = subprocess.run([sys.executable, *code], cwd=root, capture_output=True, text=True)
    return r.stdout + (f"[stderr]\n{r.stderr}" if r.stderr else "") + f"[exit {r.returncode}]\n"


def fixture_pre_promote():
    with tempfile.TemporaryDirectory() as t:
        return _run(make_project(t), [str(ENGINE / "pre_promote.py")])


def fixture_promote_steps():
    probe = ("import sys; sys.path.insert(0, %r); import promote as p\n"
             "for s in p.CFG['promote.steps']:\n"
             "    print(f\"{s['name']:>4} -> step {p.shown(s['name']):>2}  {s['title_words']}\")" % str(ENGINE))
    with tempfile.TemporaryDirectory() as t:
        return _run(make_project(t), ["-c", probe])


GOLDENS = {"fixture.pre_promote.txt": fixture_pre_promote,
           "fixture.promote_steps.txt": fixture_promote_steps}
