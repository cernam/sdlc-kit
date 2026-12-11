#!/usr/bin/env python3
"""
apply_<id>_<what>.py - sdlc-kit apply script (verify-then-write)

<One paragraph: what this changes and why.>

FILES
  <path>    <what changes>

NOT TOUCHED
  <what a reader might expect to change, and does not>

Run from the repo root, on dev: python3 apply_<id>_<what>.py
On success a script that changes a gate, a governing document or the
database files itself into docs/plans/ and writes .claude/handoff.json with
the step-11 files and message, so the next command is python3 promote.py
(PR5). A transient script drops check_destination() and finish().
Revert: git checkout <paths>
Backups: .claude/.backups/<tag>-<timestamp>/; tools/clean_backups clears them.
"""
import datetime
import hashlib
import importlib.util
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

TARGET = Path("<path>")
OLD = "<exact text, read from the real file>"
NEW = "<replacement>"
MUST_SURVIVE = ["<a string that must still be there afterwards>"]
TAG = "<type and number, lower case: ch0091>"  # the tag ship.py derives, so step 10 expects the backup set (CH0091-TOOL-2611181905)
SUBJECT = "<ID> <one line: why, and the test decision>"
BACKUPS = Path(".claude/.backups")
PLANS = Path("docs/plans")
HANDOFF = Path(".claude/handoff.json")
# Untracked-type findings a commit clears: pre_promote.py sections 4 and 7.
# A finding in any other section is never expected; it stops promote.py step 10.
ADOPTABLE = ("4", "7")
# Findings that stop promote.py step 10 for the owner's review, never the apply: Claude
# Code's permissions (section 13). A change that causes one is applied and
# handed off, and finish() says step 10 will stop on it (PR5b).
REVIEW = ("13",)
# A notice, never a stop and never a reason to refuse: Inbox rows untriaged
# past the Monday review (section 14, CH0006).
NOTICE = ("14",)


# sdlc-kit #33: once main() writes, its undo is registered here, so any
# fail() after that restores the file and removes this run's backup set,
# whoever calls it (gov() included) and whether or not it passes undo.
_UNDO = []


def fail(m, undo=None):
    undo = undo or (_UNDO[-1] if _UNDO else None)
    if undo:
        undo()
    print(f"\n[ABORTED] {m}\n  "
          + ("Everything restored." if undo else "No changes written."))
    sys.exit(1)


def run(*a):
    return subprocess.run(list(a), capture_output=True, text=True, timeout=300)


def backup(*paths):
    """Copy each file to .claude/.backups/<TAG>-<timestamp>/<its path>.
    Never beside the original (CB1): a backup whose name begins with a
    tracked file's name turns a truncated `rm` into deleting the real file."""
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    root = BACKUPS / f"{TAG}-{stamp}"
    for p in paths:
        dst = root / p
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(Path(p).read_bytes())
    print(f"[ok] Backup: {root}/")
    return root


def gov():
    """(findings, blocking). The report has two shapes; read both."""
    out = run(sys.executable, "tools/check_governance.py").stdout
    if re.search(r"^\s*CLEAN\b", out, re.M):
        return 0, 0
    m = re.search(r"(\d+) finding\(s\); (\d+) blocking", out)
    if not m:
        fail("could not read the governance report.")
    return int(m.group(1)), int(m.group(2))


def findings():
    """Keys of pre_promote.py's FLAGs (PR5): one per item, else section|msg."""
    out = run(sys.executable, "pre_promote.py", "--quiet", "--json").stdout
    line = next((l for l in out.splitlines() if l.startswith("FINDINGS_JSON ")), None)
    if line is None:
        raise RuntimeError("pre_promote.py printed no FINDINGS_JSON line")
    keys = []
    for f in json.loads(line[len("FINDINGS_JSON "):]):
        keys += ([f"{f['section']}|{i}" for i in f["items"]]
                 or [f"{f['section']}|{f['msg']}"])
    return keys


def expected_keys(before, after, files):
    """The findings promote.py step 10 may pass (PR5): untracked-type ones
    (sections 4 and 7) that are new since `before` or name a file this commit
    carries. Every other finding stops step 10, even one that names a listed file."""
    out = []
    for k in after:
        sec, _, rest = k.partition("|")
        words = rest.split()
        path = words[0] if words else ""
        if sec in ADOPTABLE and (k not in before or path in files):
            out.append(k)
    return out


def check_destination():
    """Pre-flight: on success this script files itself into docs/plans/."""
    dest = PLANS / Path(__file__).name
    if dest.exists():
        fail(f"{dest} already exists; rename this script.")
    return dest


def sha256(path):
    """Raw bytes, as promote.py's sha256_of() hashes them; None for a deleted
    file, as it gives too (CH0088-OPS-2611180922)."""
    if not Path(path).is_file():
        return None
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def check_followups(followups):
    """CH0006. Each follow-up is {"type", "area", "item"}: the type and area
    from the lists in tools/sync_backlog.py (CLAUDE.md's), the item one line
    with no '|'. promote.py step 17 files them in the Inbox with fresh IDs."""
    spec = importlib.util.spec_from_file_location(
        "sync_backlog_template", "tools/sync_backlog.py")
    sb = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sb)
    out = []
    for fu in followups:
        item = " ".join(str(fu.get("item", "")).split()) if isinstance(fu, dict) else ""
        if (not item or "|" in item or fu.get("type") not in sb.TYPES
                or fu.get("area") not in sb.AREAS):
            raise ValueError(f"bad follow-up {fu!r}: type one of {sb.TYPES}, "
                             f"area one of {sb.AREAS}, a one-line item with no '|'")
        out.append({"type": fu["type"], "area": fu["area"], "item": item})
    return out


def finish(ticket, files, message, before, undo, followups=()):
    """Last step (PR5): file this script into docs/plans/, print the diff, and
    write .claude/handoff.json for promote.py. `files` are the step-11 paths
    other than this script. A failure moves the script back and reverts."""
    me = Path(__file__).resolve()
    dest = PLANS / me.name

    def back():
        if dest.exists() and not me.exists():
            dest.rename(me)
        undo()

    me.rename(dest)
    try:
        files = sorted(set(files) | {dest.as_posix()})
        tracked = [f for f in files
                   if run("git", "ls-files", "--error-unmatch", "--", f).returncode == 0]
        if tracked:
            print("\n" + run("git", "--no-pager", "diff", "--", *tracked).stdout.rstrip())
        for f in files:
            if f not in tracked:
                n = len(Path(f).read_text(encoding="utf-8", errors="replace").splitlines())
                print(f"  new: {f} ({n} lines)")
        after = findings()
        exp = expected_keys(before, after, files)
        # PR5b: findings this change caused that a handoff may not expect. In a
        # REVIEW section they are applied and handed off, and step 10 stops on them
        # for the owner. Anywhere else (a receipt FAIL...) something is broken.
        caused = [k for k in after if k not in before and k not in exp
                  and k.partition("|")[0] not in NOTICE]
        review = [k for k in caused if k.partition("|")[0] in REVIEW]
        broken = [k for k in caused if k not in review]
        if broken:
            raise RuntimeError("this change causes finding(s) that mean something "
                               "is broken: " + "; ".join(k[:120] for k in broken))
        h = {"ticket": ticket, "script": dest.as_posix(),
             "written": datetime.datetime.now().isoformat(timespec="seconds"),
             "head": run("git", "rev-parse", "HEAD").stdout.strip(),
             "files": {f: sha256(f) for f in files},
             "message": message,
             "expected": exp,
             "followups": check_followups(followups)}
        HANDOFF.write_text(json.dumps(h, indent=2) + "\n", encoding="utf-8")
    except Exception as e:  # noqa: BLE001 - anything here means: put it back
        fail(f"finish failed ({e}); {dest} moved back.", back)
    print(f"\n[ok] Filed as {dest}; {HANDOFF} written for promote.py "
          f"({len(h['expected'])} expected finding(s)).")
    if review:
        print("\nREVIEW: step 10 will show these and ask you to confirm you reviewed "
              "them (PR5b, CH0003):")
        print("\n".join("  " + k[:150] for k in review))
    print("\nNEXT: python3 promote.py")


def check_own_names():
    """Pre-flight (CH0003): compile() catches syntax, not a name this script
    uses but never defines. CH0002's first dry-run died on one (PLANS)."""
    r = run(sys.executable, "tools/check_names.py", __file__)
    if r.returncode != 0:
        fail("this script uses names it never defines:\n" + r.stdout.rstrip())


def retire_stale_handoff():
    """Pre-flight (CH0003): a handoff naming another HEAD was left by a
    promote that did not use it; retire it. One naming this HEAD is pending."""
    if not HANDOFF.exists():
        return
    try:
        at = json.loads(HANDOFF.read_text(encoding="utf-8"))["head"]
    except (ValueError, KeyError, TypeError, OSError):
        at = None
    if at == run("git", "rev-parse", "HEAD").stdout.strip():
        fail(f"{HANDOFF} names this HEAD: a handoff from another script is pending.")
    HANDOFF.replace(HANDOFF.with_name("handoff.last.json"))
    print(f"[ok] Retired a stale {HANDOFF} (it named another HEAD) as handoff.last.json.")


def main():
    check_own_names()
    branch = run("git", "--no-optional-locks", "rev-parse", "--abbrev-ref",
                 "HEAD").stdout.strip()
    if branch != "dev":
        fail(f"on '{branch}', expected 'dev'.")
    retire_stale_handoff()
    check_destination()
    old = TARGET.read_text(encoding="utf-8")
    if NEW in old:
        fail("already applied.")
    if old.count(OLD) != 1:
        fail(f"expected exactly 1 anchor, found {old.count(OLD)}.")
    print("[ok] Pre-flight passed.")

    f0, _ = gov()
    drift0 = run(sys.executable, "tools/sync_backlog.py").stdout
    try:
        before = findings()
    except RuntimeError as e:
        fail(str(e))

    new = old.replace(OLD, NEW, 1)
    if OLD in new:
        fail("post-check failed: the old text survived.")
    for needle in MUST_SURVIVE:
        if needle not in new:
            fail(f"post-check failed: lost {needle!r}.")
    saved = backup(TARGET)     # after the checks that need none, so a refusal leaves no set

    def undo():
        TARGET.write_text(old, encoding="utf-8")
        shutil.rmtree(saved, ignore_errors=True)

    _UNDO.append(undo)
    TARGET.write_text(new, encoding="utf-8")
    try:
        f1, b1 = gov()
        if b1 != 0 or f1 > f0:
            fail(f"governance went {f0} -> {f1} finding(s), {b1} blocking.")
        if run(sys.executable, "tools/sync_backlog.py").stdout != drift0:
            fail("the backlog drift report changed.")
        sc = run(sys.executable, "tools/static_checks.py")
        if sc.returncode != 0 or "PASSED" not in sc.stdout:
            fail("static_checks.py no longer passes.")
    except Exception as e:  # noqa: BLE001 - a check that cannot run is a failed check (#33)
        fail(f"a post-check could not run: {type(e).__name__}: {e}")
    print(f"[ok] Applied. Governance {f0} -> {f1} finding(s); "
          f"static_checks.py PASSED.")
    finish(TAG.upper(), [str(TARGET)], SUBJECT, before, undo)
    print("\nCLEANUP, after the promote, as a line of its own "
          "(promote.py also runs it at step 20):")
    print("  tools/clean_backups")


if __name__ == "__main__":
    main()
