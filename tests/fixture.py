"""The kit's fixture project (CH0108 D7): a fresh git copy per test."""
import shutil
import subprocess
from pathlib import Path

FIXTURE = Path(__file__).resolve().parent / "fixture-project"


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), *args], check=True,
                          capture_output=True, text=True).stdout


def make_project(tmp, name=None):
    """Copy the fixture into tmp/<repo_folder>, commit it on main, switch to dev."""
    root = Path(tmp) / (name or "demo")
    shutil.copytree(FIXTURE, root)
    git(root, "init", "-q", "-b", "main")
    git(root, "-c", "user.email=kit@test", "-c", "user.name=kit", "add", "-A")
    git(root, "-c", "user.email=kit@test", "-c", "user.name=kit", "commit", "-q", "-m", "fixture")
    git(root, "switch", "-q", "-c", "dev")
    return root.resolve()
