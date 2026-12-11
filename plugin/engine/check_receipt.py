#!/usr/bin/env python3
"""
Read-receipt check (RR1), sdlc-kit: its folders are sdlc.toml's [receipt] scope. Read-only: it writes nothing.

WHY
An edit made from memory instead of from the file was the recurring miss in
this project. Before editing under src/ or tests/, Claude writes
.receipts/<ticket>.md: each file path, then the exact lines it will change,
copied from the file. At handoff this tool compares that receipt with the real
diff.

USAGE   python3 tools/check_receipt.py <ticket>
EXIT    0 = PASS, or n/a (nothing needs a receipt)
        1 = FAIL (missing receipt, a changed file not named, or a quoted line
            not found)
        2 = usage error

WHAT IT CHECKS
It runs `git diff HEAD -U0` over src/ and tests/ (tests/test-results,
node_modules and playwright-report excluded). Every removed line must appear in
the receipt, whitespace-collapsed: those are the lines the edit replaced, so a
receipt written from memory cannot have them. A hunk that only adds lines must
quote the unchanged line it follows (its anchor, read from the working tree).
Every changed file's path must appear too.
 - A new file, or a deleted file, needs only its path (a new file has no old
   lines to quote); untracked new files are listed and need nothing.
 - Lines shorter than 4 characters after trimming (a bare brace, say) are not
   checked: they would match anywhere.

WHAT IT DOES NOT PROVE
It proves the quotes are accurate and cover the change. It cannot prove they
were written BEFORE the edit. TIMING reports ON-TIME when the receipt is older
than every changed file, LATE otherwise. LATE is not a failure; the handoff
discloses it. A receipt copied from the diff passes: the reviewer and the human
still judge whether the change is right.

LATE REASON (CH0005)
A receipt may carry one line `LATE because: <reason>`, at least 10 characters
after the colon. When TIMING is LATE this tool prints `LATE REASON: <reason>`,
and promote.py step 10 shows it above "Reviewed? continue" instead of stopping. No
such line, two of them, or a reason too short: no LATE REASON line, and the
note under TIMING says which.
"""
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kitconfig  # noqa: E402
try:
    _CFG = kitconfig.load()
except kitconfig.KitConfigError as e:
    sys.exit(f"check_receipt.py: {e}")
ROOT = _CFG.root
RECEIPT_DIR = ".receipts"
SCOPE = _CFG["receipt.scope"]
EXCLUDE = [":(exclude)tests/test-results", ":(exclude)tests/node_modules",
           ":(exclude)tests/playwright-report"]
MIN_LEN = 4
# CH0005: the written reason for a late receipt. This tool owns the format.
LATE_REASON = re.compile(r"^LATE because:(.*)$", re.M)
REASON_MIN = 10
TICKET = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")


def git(*args):
    p = subprocess.run(
        ["git", "-c", "core.quotepath=off", "--no-optional-locks", *args],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
        errors="replace")
    if p.returncode != 0:
        print(f"RECEIPT: git {' '.join(args[:2])} failed: {p.stderr.strip()}")
        sys.exit(2)
    return p.stdout


def late_reason(raw):
    """CH0005. (reason, None) for exactly one `LATE because:` line holding at
    least REASON_MIN characters, else (None, why)."""
    found = [m.strip() for m in LATE_REASON.findall(raw)]
    if not found:
        return None, "no 'LATE because:' line in the receipt"
    if len(found) > 1:
        return None, f"{len(found)} 'LATE because:' lines; write one"
    if len(found[0]) < REASON_MIN:
        return None, f"the reason is under {REASON_MIN} characters"
    return found[0], None


def norm(s):
    return re.sub(r"\s+", " ", s).strip()


def parse(diff):
    files, cur, hunk, in_hunk = [], None, None, False
    for ln in diff.splitlines():
        if ln.startswith("diff --git "):
            path = ln.rsplit(" b/", 1)[-1]
            cur = {"path": path, "new": False, "deleted": False,
                   "binary": False, "hunks": []}
            files.append(cur)
            hunk, in_hunk = None, False
        elif cur is None:
            continue
        elif ln.startswith("@@"):
            m = re.match(r"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", ln)
            hunk = {"header": ln.split("@@")[1].strip() if "@@" in ln else ln,
                    "new_start": int(m.group(3)) if m else 0, "lines": []}
            cur["hunks"].append(hunk)
            in_hunk = True
        elif in_hunk:
            if ln[:1] in (" ", "+", "-"):
                hunk["lines"].append((ln[0], ln[1:]))
        elif ln.startswith("new file mode"):
            cur["new"] = True
        elif ln.startswith("deleted file mode"):
            cur["deleted"] = True
        elif ln.startswith("Binary files") or ln.startswith("GIT binary patch"):
            cur["binary"] = True
    return files


def main():
    if len(sys.argv) != 2 or not TICKET.match(sys.argv[1]):
        print(f"usage: {kitconfig.command('check_receipt', _CFG)} <ticket>   "
              "(letters, digits, - and _ only)")
        return 2
    ticket = sys.argv[1]
    diff = git("diff", "HEAD", "-U0", "--no-color", "--no-ext-diff",
               "--no-renames", "--", *SCOPE, *EXCLUDE)
    untracked = [p for p in git("ls-files", "--others", "--exclude-standard",
                                "--", *SCOPE, *EXCLUDE).splitlines() if p]
    files = parse(diff)

    need = []          # (file, [(header, [lines])]) for files that need quoting
    path_only = []     # changed files that need only their path named
    for f in files:
        if f["new"] or f["deleted"] or f["binary"]:
            path_only.append(f)
            continue
        keep = []
        for h in f["hunks"]:
            removed = [t for tag, t in h["lines"] if tag == "-"]
            h["removed"] = removed
            h["anchor"] = None
            if not removed and h["new_start"] > 1:
                try:
                    wt = (ROOT / f["path"]).read_text(
                        encoding="utf-8", errors="replace").splitlines()
                    a = wt[h["new_start"] - 2]
                    h["anchor"] = a
                except (OSError, IndexError):
                    pass
            keep.append(h)
        if keep:
            need.append((f, keep))

    required_new = [f for f in path_only if not f["new"]]
    if not need and not required_new:
        print(f"RECEIPT {ticket}: n/a (nothing under src/ or tests/ needs a "
              "receipt)")
        for f in path_only:
            print(f"  new file, no receipt required: {f['path']}")
        for p in untracked:
            print(f"  new untracked file, no receipt required: {p}")
        print("TIMING: n/a")
        return 0

    rpath = ROOT / RECEIPT_DIR / f"{ticket}.md"
    if not rpath.is_file():
        print(f"RECEIPT {ticket}: FAIL")
        print(f"  no receipt file at {RECEIPT_DIR}/{ticket}.md")
        print("  changed: " + ", ".join([f["path"] for f, _ in need]
                                         + [f["path"] for f in required_new]))
        print("  Fix: reopen each file, copy the exact lines to be changed "
              "into the receipt, run this again. Do not edit this checker.")
        print("TIMING: n/a")
        return 1

    raw = rpath.read_text(encoding="utf-8", errors="replace")
    text = norm(raw)
    problems, summary = [], []
    for f in required_new:
        if f["path"] not in raw:
            problems.append(f"{f['path']}: path not named in the receipt")
    for f, hunks in need:
        if f["path"] not in raw:
            problems.append(f"{f['path']}: path not named in the receipt")
        checked = short = 0
        for h in hunks:
            for t in h["removed"] + ([h["anchor"]] if h["anchor"] else []):
                n = norm(t)
                if len(n) < MIN_LEN:
                    short += 1
                    continue
                checked += 1
                if n not in text:
                    problems.append(f"{f['path']} @@ {h['header']}: not in the "
                                    f"receipt: {n[:100]}")
        summary.append(f"{f['path']} ({len(hunks)} hunk(s), {checked} line(s) "
                       f"checked, {short} too short to check)")

    status = "FAIL" if problems else "PASS"
    print(f"RECEIPT {ticket}: {status}")
    for s in summary:
        print(f"  files: {s}")
    for f in path_only:
        if f["new"]:
            print(f"  new file, no receipt required: {f['path']}")
    for p in untracked:
        print(f"  new untracked file, no receipt required: {p}")
    for p in problems[:15]:
        print(f"  problem: {p}")
    if len(problems) > 15:
        print(f"  ... and {len(problems) - 15} more")
    if problems:
        print("  Fix: reopen each cited file, copy the exact lines into the "
              "receipt, run this again. Do not edit this checker.")

    mtimes = []
    for f in [x for x, _ in need] + required_new:
        p = ROOT / f["path"]
        if p.is_file():
            mtimes.append(p.stat().st_mtime)
    if mtimes:
        late = rpath.stat().st_mtime > min(mtimes)
        print("TIMING: " + ("LATE (the receipt is newer than a changed file; "
                            "it was written after the edit)" if late
                            else "ON-TIME"))
        if late:
            reason, why = late_reason(raw)
            print(f"LATE REASON: {reason}" if reason
                  else f"  no late reason: {why}")
    else:
        print("TIMING: n/a")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
