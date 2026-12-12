#!/usr/bin/env python3
"""
Static checks: the framework, plus the checks every project runs (sdlc-kit).

Fast, no-browser checks that catch the bug classes that have broken
production. Each project's check list comes from sdlc.toml (CH0108 D6):

  kit, every project   governance (document integrity); step-numbers
                       (check 10: DEPLOY_CHECKLIST.md agrees with the
                       [promote] steps, CH0105)
  the stack's adapter  [project] adapter names one; supabase-netlify has
                       no-env-in-source (9), undeclared-props (4), syntax (5)
                       and staging-guards (8)
  the project's own    each [[checks.project]] file's CHECKS
                       (the first project registers status-lookups 3,
                       entity-nouns 2, design-system 6, backlog-drift 7)

[checks] order lists every check by name in the order it runs; with no order,
adapter checks run first, then the project's, then the kit's. A name in the
order that no source provides, a check the order leaves out, or one name from
two sources stops the run before any check: nothing is skipped silently.

The source file the checks read is [checks] source_file (default: the
version file). Copied from the first project's tools/static_checks.py at 2f6513e: the
check bodies and the report are its own.

Run:  python3 static_checks.py   (from inside the project)
Exits 0 if clean, 1 if any issue found, 2 on a setup problem.
"""
import importlib.util
import os
import re
import subprocess  # noqa: F401  (kept from the original; checks may use it)
import sys
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
KIT = os.path.dirname(HERE)                       # .../plugin/engine -> .../plugin
sys.path.insert(0, HERE)
import kitconfig  # noqa: E402

try:
    CFG = kitconfig.load()
except kitconfig.KitConfigError as e:
    sys.exit(f"static_checks.py: {e}")
ROOT = str(CFG.root)
APP = os.path.join(ROOT, CFG["checks.source_file"])

issues = []
warnings = []


def read_app():
    with open(APP, "r", encoding="utf-8") as f:
        return f.read()


def check_governance(_src):
    """Governing-document integrity, via tools/check_governance.py.

    The Sep 30 audit found six false statements across the governing docs.
    FOUR of the six were found by a mechanical assertion rather than by
    reading, including the two that mattered: SDLC-PLAYBOOK 3.2, which told
    Claude to run a unit runner that has never existed here, and SP1's design
    doc, which claimed its work was unbuilt five days after it shipped and was
    one increment from being frozen that way.

    Reading a document carefully does not verify it. For an agent, a
    confidently wrong document is worse than no document, because the agent
    obeys it.

    REPORT-ONLY at first, on the same ratchet as the design gate: a category
    moves into check_governance.BLOCKING once its count reaches zero, and then
    it can never regress. A gate that fails the build on its first day gets
    bypassed, and a bypassed gate teaches the bypass.

    Degrades to a warning if the checker is missing or throws. A governance
    check must never be the reason a build cannot run.
    """
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import check_governance as gov
        blocking, note = gov.gate_report()
    except Exception as e:
        warnings.append(f"governance check skipped ({type(e).__name__}: {e}). "
                        f"See tools/check_governance.py.")
        return
    for b in blocking:
        issues.append(b)
    if note:
        warnings.append(note)


def check_step_numbers(_src):
    """CH0105-DOC-2612081858. DEPLOY_CHECKLIST.md is the gate authority and
    promote.py prints its step numbers from sdlc.toml's [promote] steps (sdlc-kit,
    CH0108); this keeps the two in agreement. Blocking: the checklist numbers its steps 1 to N, in order,
    with no letter and no gap, and every step promote.py walks lands on the
    checklist step whose title carries that step's words."""
    steps = CFG["promote.steps"]
    words = {s["name"]: s["title_words"] for s in steps}
    table = {s["name"]: s["shown"] for s in steps}
    try:
        with open(os.path.join(ROOT, "DEPLOY_CHECKLIST.md"), encoding="utf-8") as f:
            titles = re.findall(r"^- \[ \] \*\*(\S+?)\. (.*?)\*\*", f.read(), re.M)
    except OSError as e:
        issues.append(f"check 10 could not read DEPLOY_CHECKLIST.md "
                      f"({type(e).__name__}: {e}) (CH0105)")
        return
    nums = [t[0] for t in titles]
    if nums != [str(i) for i in range(1, len(nums) + 1)]:
        issues.append("DEPLOY_CHECKLIST.md does not number its steps 1 to N in order: "
                      + ", ".join(nums) + " (CH0105)")
        return
    title = dict(titles)
    for name, n in table.items():
        if words[name] not in title.get(str(n), ""):
            issues.append(f"promote.py prints its step {name!r} as step {n}, but "
                          f"DEPLOY_CHECKLIST.md step {n} is "
                          f"{title.get(str(n), 'missing')!r}, not the {words[name]!r} step (CH0105)")


def _load(path, label):
    spec = importlib.util.spec_from_file_location(f"sdlc_checks_{label}", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    for name, value in (("issues", issues), ("warnings", warnings), ("ROOT", ROOT), ("APP", APP)):
        setattr(mod, name, value)
    return mod.CHECKS


def ordered_checks():
    """Every check this project runs, in [checks] order. Stops (exit 2) on a
    name no source provides, a check the order leaves out, or a duplicate."""
    sources = []
    adapter = CFG["project.adapter"]
    try:
        adapter_dir = kitconfig.adapter_dir(CFG, KIT)   # sdlc-kit #31
    except kitconfig.KitConfigError as e:
        sys.exit(f"static_checks.py: {e}")
    if adapter_dir:
        path = os.path.join(adapter_dir, "checks.py")
        if not os.path.exists(path):
            sys.exit(f"static_checks.py: [project] adapter = {adapter!r}, but {path} does not exist")
        sources.append((f"adapter {adapter}", _load(path, "adapter")))
    for i, entry in enumerate(CFG["checks.project"]):
        path = os.path.join(ROOT, entry["file"])
        if not os.path.exists(path):
            sys.exit(f"static_checks.py: [[checks.project]] file {entry['file']!r} does not exist")
        sources.append((entry["file"], _load(path, f"project{i}")))
    sources.append(("kit", {"governance": check_governance, "step-numbers": check_step_numbers}))

    found = {}
    for where, checks in sources:
        for name, fn in checks.items():
            if name in found:
                sys.exit(f"static_checks.py: check {name!r} comes from both {found[name][0]} and {where}")
            found[name] = (where, fn)
    order = CFG["checks.order"] or list(found)
    unknown = [n for n in order if n not in found]
    left_out = [n for n in found if n not in order]
    if unknown or left_out:
        sys.exit("static_checks.py: [checks] order "
                 + (f"names {unknown}, which no source provides" if unknown else "")
                 + ("; " if unknown and left_out else "")
                 + (f"leaves out {left_out}" if left_out else ""))
    return [found[n][1] for n in order]


def main():
    print(f"{CFG['project.name']} static checks")
    print("=" * 50)
    if not os.path.exists(APP):
        print(f"  ERROR: {APP} not found.")
        sys.exit(2)

    src = read_app()
    for check in ordered_checks():
        check(src)

    if warnings:
        print(f"\n  {len(warnings)} warning(s):")
        for w in warnings:
            print(f"    ! {w}")

    if issues:
        print(f"\n  FAILED — {len(issues)} issue(s):")
        for i in issues:
            print(f"    ✗ {i}")
        sys.exit(1)
    else:
        print("\n  PASSED — no blocking issues found.")
        if warnings:
            print("  (warnings above are non-blocking but worth a look)")
        sys.exit(0)


if __name__ == "__main__":
    main()
