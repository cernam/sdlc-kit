#!/usr/bin/env python3
"""
test_check_names.py - proof for CH0003: tools/check_names.py finds a name a
file uses but never defines, and raises no false alarm on ordinary Python.

Cases (docs/plans/ticket-CH0003-TOOL-2610241100-plan.md, "Tests"):
  1 a clean file
  2 the PLANS case: a function reads a module constant that was never defined,
    reported with its line
  3 an undefined name read at module level
  4 no false alarm: builtins, imports, a global assigned in a function,
    comprehensions, closures, class bodies, except/with targets, lambdas,
    f-strings, keyword-only and starred parameters
  5 the apply-script template is clean
  6 a syntax error exits 1
  7 no file given exits 2

Run: python3 tools/test_check_names.py
     python3 tools/test_check_names.py --tool-src <path>   test another check_names.py
Exit 0 when every case passes, 1 otherwise.
"""
import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
KIT = Path(__file__).resolve().parent.parent
failures = []

PLANS_CASE = """from pathlib import Path
PLAN = Path("docs/plans/ticket-x-plan.md")


def check_destination():
    dest = PLANS / Path(__file__).name
    return dest
"""

ORDINARY = """import os
from pathlib import Path as P
X = 1


def f(a, *args, b=2, **kw):
    global G
    G = 3
    y = [i for i in range(3) if i]
    z = {k: v for k, v in kw.items()}
    g = (lambda q: q + a)
    try:
        pass
    except ValueError as e:
        print(e)
    with open(os.devnull) as fh:
        fh.read()
    for w in y:
        print(w)

    def inner():
        return y, X, G, g, args, b
    return f"{y} {z} {P}", inner


class C:
    attr = X

    def m(self):
        return self.attr, C, super().__init__()


def uses_g():
    return G
"""


def check(ok, label):
    print(("  PASS  " if ok else "  FAIL  ") + label)
    if not ok:
        failures.append(label)
    return ok


def main():
    src = KIT / "plugin" / "engine" / "check_names.py"
    if "--tool-src" in sys.argv:
        src = Path(sys.argv[sys.argv.index("--tool-src") + 1]).resolve()
    spec = importlib.util.spec_from_file_location("check_names_under_test", src)
    cn = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cn)
    print(f"test_check_names.py - CH0003 ({src})")

    check(cn.undefined("import sys\nX = 1\n\ndef f():\n    return X, sys.argv\n") == {},
          "1  a clean file reports nothing")
    found = cn.undefined(PLANS_CASE)
    check(found == {"PLANS": [6]}, f"2  the PLANS case is reported with its line ({found})")
    check(cn.undefined("print(UNDEFINED_AT_TOP)\n") == {"UNDEFINED_AT_TOP": [1]},
          "3  an undefined name read at module level is reported")
    found = cn.undefined(ORDINARY)
    check(found == {}, f"4  no false alarm on ordinary Python ({found})")

    def cli(*args, text=None):
        with tempfile.TemporaryDirectory(prefix="ch0003-names-") as tmp:
            paths = list(args)
            if text is not None:
                p = Path(tmp) / "x.py"
                p.write_text(text, encoding="utf-8")
                paths.append(str(p))
            return subprocess.run([sys.executable, str(src), *paths],
                                  capture_output=True, text=True)
    tpl = KIT / "plugin" / "skills" / "apply-script" / "template.py"
    r = cli(str(tpl))
    check(r.returncode == 0 and "no undefined names" in r.stdout,
          "5  the apply-script template is clean")
    r = cli(text="def broken(:\n")
    check(r.returncode == 1 and "syntax error" in r.stdout, "6  a syntax error exits 1")
    r = cli()
    check(r.returncode == 2, "7  no file given exits 2")
    r = cli(text=PLANS_CASE)
    check(r.returncode == 1 and "PLANS is used but never defined" in r.stdout,
          "2b the command line reports the PLANS case and exits 1")

    print(f"\n{'FAILED' if failures else 'PASSED'}: {len(failures)} failure(s).")
    return 1 if failures else 0


class CheckNames(unittest.TestCase):
    """sdlc-kit: runs the script's own cases under unittest."""
    def test_all_cases(self):
        self.assertEqual(main(), 0, failures)


if __name__ == "__main__":
    sys.exit(main())
