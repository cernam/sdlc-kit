"""Rewrite the fixture goldens on purpose (CH0108 D19), printing the diff to put
in the handoff. Run from the kit: uv run python -m tests.update_goldens"""
import difflib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from goldens import GOLDEN, GOLDENS  # noqa: E402

for name, make in GOLDENS.items():
    path = GOLDEN / name
    old = path.read_text() if path.exists() else ""
    new = make()
    if new == old:
        print(f"{name}: unchanged")
        continue
    sys.stdout.writelines(difflib.unified_diff(old.splitlines(True), new.splitlines(True), f"a/{name}", f"b/{name}"))
    path.write_text(new)
    print(f"{name}: rewritten")
