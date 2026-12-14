#!/usr/bin/env python3
"""
pre_promote.py - read the state the checklist assumes you remember.
sdlc-kit (CH0108): every project value the P0 inventory quoted comes from
sdlc.toml (a few generic paths, e.g. docs/BACKLOG.md in notes, stay as written); the history
below is the first project's, kept because it is why each section exists.

REPORTS ONLY. Exit code is 0, except when sdlc.toml or the project root
cannot be read: kitconfig then stops the run with exit 1 (CH0108 D3).
Reads; never writes. Not wired into
build.py, not a hook, not referenced by DEPLOY_CHECKLIST.md. It cannot block a
deploy and it cannot stand between the real user and a fix.

WHY THIS EXISTS

On Oct 2 2026, 15 of DEPLOY_CHECKLIST.md's 17 steps had no mechanical
verification. That is mostly deliberate: the two that do gate - static_checks
inside `build.py --deploy` and the E2E suite on the draft - are the two that
protect something irreversible. The loop is a PROMOTE discipline and it is good
at that.

What it was never built to do is keep the index of itself true. Bookkeeping
lands on either side of the promote, risks nothing for the real user, and so
never got a gate. Every drift found on Oct 2 2026 sat in that space:

  - T1 absent from the Shipped table. sync_backlog.py DID report this, four
    times, and was overridden by an assertion that the step was done.
  - RD11 still in the Next index. Step 10b then said "remove the entry from Next";
    drift_report() only compares shipped commits against the SHIPPED table, so
    that half of the step is checked by nothing.
  - RD9 still blocked by RD11, which had shipped. No step covers the
    second-order consequences of a ship.
  - tests/RUBRICS.md still listing a resolved item under "Still open".
  - tests/e2e/helpers.js asserting in a comment that a control is "always in
    the viewport", falsified by RD11's measurements.
  - tests/capture_rd11.js untracked, while .gitignore and
    docs/archive/RD11-FINDINGS-2026-10-02.md both name it as the thing that regenerates
    the evidence. check_governance.py A2 cannot see this: resolve() tests
    os.path.exists, not git, so a dangling reference to an untracked file reads
    clean here and breaks on a fresh clone.
  - build.py's header saying v2.0 while the app's release line says v2.4.0, against
    SDLC.md's rule that both move on a release.

WHY REPORT-ONLY, AND NOT A GATE

Nothing was wrongly ALLOWED. check_design_system.py even caught an off-scale
border-radius and reverted RD3a's first attempt. The failure was observation,
not enforcement, and a gate does not fix observation. sync_backlog.py made this
call already, in its own words: "Failing a deploy over a markdown table is how
you train someone to bypass the gate." docs/BACKLOG.md puts the general form of
it better: "A gate reporting clean is evidence about the gate's coverage, not
about the repo."

WHAT IT CANNOT DO

It cannot fix self-attestation. SDLC.md says it outright: "the evidence is
produced by the same party making the claim. Read the outputs, not the claims."
G6, which would have bound gate results to a diff hash, is closed unbuilt. A
tool written by an agent, whose output that agent pastes, narrows what can be
FORGOTTEN and not what could be MISREPORTED. The CHECKPOINTS block in
CLAUDE.md is the only mechanism in this process that resists that, because a
quoted sentence cannot be produced without opening the file. Use both.

Several checks below are seeded tables rather than general rules, because the
general version is semantic and a tool cannot read prose. Their durable home is
A3, the single-answer fact registry - the fenced `json governance:facts` block
in CLAUDE.md, which already exists for exactly this. Each seeded entry says so.

Usage:  python3 pre_promote.py            (from the repo root)
        python3 pre_promote.py --quiet    (findings only, no OK lines)
        python3 pre_promote.py --ticket TP4   (section 10 checks that receipt)
        python3 pre_promote.py --quiet --json (PR5: adds a FINDINGS_JSON line)
"""
import datetime
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import kitconfig  # noqa: E402

try:
    CFG = kitconfig.load()
except kitconfig.KitConfigError as e:
    sys.exit(f"pre_promote.py: {e}")
ROOT = str(CFG.root)
BACKLOG = CFG["backlog.file"]
TESTS = CFG["tests.dir"]
APP = CFG["version.file"]
VERSION_FILES = [APP, *CFG["version.also_in"]]
PREFIX = CFG["version.prefix"]
SCOPE = CFG["receipt.scope"]

FINDINGS = []
QUIET = "--quiet" in sys.argv


def git(*args):
    return subprocess.run(["git", "-C", ROOT, "--no-optional-locks", *args],
                          capture_output=True, text=True,
                          timeout=30).stdout.strip()


def read(rel):
    p = os.path.join(ROOT, rel)
    if not os.path.exists(p):
        return ""
    with open(p, encoding="utf-8", errors="replace") as f:
        return f.read()


SECTION = [""]


def section(title):
    SECTION[0] = title.split(".", 1)[0]
    print(f"\n{title}")
    print("-" * len(title))


def ok(msg):
    if not QUIET:
        print(f"  ok    {msg}")


def note(msg, cite, items=()):
    """A finding. `cite` names the document line that makes it one; `items`
    are the files it is about, printed under it and listed by --json (PR5)."""
    FINDINGS.append((SECTION[0], msg, cite, list(items)))
    print(f"  FLAG  {msg}")
    print(f"          required by: {cite}")
    for it in items:
        print(f"            {it}")


# --------------------------------------------------------------------------- #
def check_position():
    section("1. Position")
    branch = git("rev-parse", "--abbrev-ref", "HEAD")
    print(f"  branch: {branch}")

    ahead = git("log", "--oneline", "main..dev")
    behind = git("log", "--oneline", "dev..main")
    if ahead:
        print(f"  dev is ahead of main by {len(ahead.splitlines())} commit(s)")
    if behind:
        note(f"main is ahead of dev by {len(behind.splitlines())} commit(s)",
             "DEPLOY_CHECKLIST.md step 12 - fast-forward expected")
    if not ahead and not behind:
        ok("dev and main in sync")

    for b in ("dev", "main"):
        un = git("log", "--oneline", f"origin/{b}..{b}")
        if un:
            note(f"{b} has {len(un.splitlines())} commit(s) not pushed",
                 "DEPLOY_CHECKLIST.md step 20 - back up off-machine")
    return branch


# --------------------------------------------------------------------------- #
def shipped_rows():
    """[(id, hash)] from the Shipped table."""
    out, in_shipped = [], False
    for line in read(BACKLOG).splitlines():
        if line.startswith("## Shipped"):
            in_shipped = True
            continue
        if in_shipped and line.startswith("## "):
            break
        if in_shipped and line.startswith("| "):
            cells = [c.strip() for c in line.strip("|").split("|")]
            if len(cells) >= 3 and cells[0] not in ("ID", "---"):
                out.append((cells[0], cells[-1].strip("`")))
    return out


def _backlog_tool():
    """The project's backlog script, sdlc.toml [backlog] tool (CH0108 D5).
    Loaded once and reused, as the original's `import sync_backlog` was."""
    if "sync_backlog" in sys.modules:
        return sys.modules["sync_backlog"]
    import importlib.util
    path = os.path.join(ROOT, CFG["backlog.tool"])
    sys.path.insert(0, os.path.dirname(path))
    spec = importlib.util.spec_from_file_location("sync_backlog", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["sync_backlog"] = mod
    spec.loader.exec_module(mod)
    return mod


def check_backlog():
    section("3. Backlog index (step 9)")
    has_tool = bool(CFG["backlog.tool"])   # D4 kind 4: blank-setting guard
    if not has_tool:
        ok("no [backlog] tool in sdlc.toml; drift, index and ID checks skipped")
        missing, unknown, n = {}, set(), None
    else:
        try:
            sync_backlog = _backlog_tool()
            missing, unknown, n = sync_backlog.drift_report()
        except Exception as e:
            print(f"  (could not run drift_report: {e})")
            missing, unknown, n = {}, set(), 0

    if missing:
        for tid, (h, subj) in missing.items():
            note(f"{tid} ({h}) shipped on main but has no Shipped row",
                 "DEPLOY_CHECKLIST.md step 9 - the ship step moves the row into Shipped")
    elif n is not None:
        ok(f"Shipped table complete ({n} entries)")
    for h in sorted(unknown):
        note(f"Shipped table cites {h}, which is not on main",
             "docs/BACKLOG.md:9 - the table covers every ticket")

    # The half of step 9 that nothing else checks.
    ship_ids = {i for i, _ in shipped_rows() if i not in ("-", "\u2014")}
    body = read(BACKLOG)
    tail = body.split("## Next", 1)[1] if "## Next" in body else ""
    still_listed, blockers = [], []
    # Each table below "## Next" has its OWN columns: | ID | Title | State |,
    # | ID | Title | Audit | Cost | Blocked by |, | ID | Title | Note |, and
    # | ID | Title |. Reading cells[-1] matched a State cell listing shipped
    # commits (correct history) and Title prose like "breaks an F1 selector" -
    # six false positives. Find the Blocked-by column by name, per table.
    blocked_col = None
    for line in tail.splitlines():
        if not line.startswith("| "):
            blocked_col = None if line.strip() and not line.startswith("|") \
                else blocked_col
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if not cells:
            continue
        if cells[0] == "ID":
            blocked_col = (cells.index("Blocked by")
                           if "Blocked by" in cells else None)
            continue
        if set("".join(cells)) <= set("-: "):
            continue
        if cells[0] in ship_ids:
            still_listed.append(cells[0])
        if blocked_col is not None and len(cells) > blocked_col:
            for sid in ship_ids:
                if re.search(rf"\b{re.escape(sid)}\b", cells[blocked_col]):
                    blockers.append((cells[0], sid))

    for tid in sorted(set(still_listed)):
        note(f"{tid} is in Shipped AND still listed below '## Next'",
             "DEPLOY_CHECKLIST.md step 9 - 'moves the ticket's row out of the Inbox or Up next'")
    for tid, sid in sorted(set(blockers)):
        note(f"{tid} is still blocked by {sid}, which has shipped",
             "docs/BACKLOG.md:11 - a constraint on unbuilt work must stay true")
    if not still_listed and not blockers:
        ok("no shipped ticket lingering in Next, no dead blockers")

    if not has_tool:
        return
    # The header line carries state. tools/sync_backlog.py --index verifies it
    # (BK1) and the pre-push hook runs the same function, so this report and
    # the gate cannot disagree. The header names the commit production was
    # DEPLOYED from, the last commit on main that touched src/, not main's tip.
    try:
        _sb = _backlog_tool()
        idx_ok, idx_msg = _sb.index_report()[:2]
    except Exception as e:
        idx_ok, idx_msg = False, f"could not run index_report: {e}"
    if idx_ok:
        ok(idx_msg)
    else:
        note(idx_msg, "docs/BACKLOG.md:4 - 'Living index. Current as of ...'; "
             "fix: python3 tools/sync_backlog.py --index --fix")

    # CH0001: the change-request ID sequence. Report only, like the rest of
    # this file; promote.py step 10 stops on a section 3 FLAG for the owner, and
    # static_checks does not block a deploy over a table.
    try:
        _sb = _backlog_tool()
        rep = _sb.id_report()
    except Exception as e:
        note(f"could not run id_report: {e}", "tools/sync_backlog.py (CH0001)")
        return
    cite = ("CLAUDE.md, Before any code - one counter across all types, the "
            "highest plus one; a withdrawn ticket keeps its number (CH0001)")
    for n, ids in sorted(rep["duplicates"].items()):
        note(f"ticket number {n:04d} is used by {len(ids)} rows", cite, ids)
    for n in rep["gaps"]:
        note(f"ticket number {n:04d} is missing from the sequence", cite)
    for tid, why in rep["bad"]:
        note(f"{tid}: {why}", cite)
    if not (rep["duplicates"] or rep["gaps"] or rep["bad"]):
        ok(f"ID sequence: {len(rep['ids'])} new-scheme ID(s), no duplicates or gaps")


# --------------------------------------------------------------------------- #
PATH_EXT = (".py", ".js", ".json", ".md", ".css", ".jsx", ".sql", ".sh", ".toml")


def check_dangling_refs():
    """A2's blind spot: resolve() tests the filesystem, not git."""
    section("4. References to files git does not track")
    tracked = set(git("ls-files").splitlines())
    md = [f for f in tracked if f.endswith(".md")]
    # A path is NOT a finding when check_governance.py already exempts it, nor
    # when .gitignore deliberately excludes it. Both were false positives on
    # the first run: env.local.json and results.json are in ALLOW_ABSENT, and
    # .netlify/ is gitignored on purpose.
    allowed = set(CFG["governance.allow_absent"])   # sdlc.toml (CH0108)
    found = {}
    for rel in md:
        for ref in set(re.findall(r"`([A-Za-z0-9_./-]+)`", read(rel))):
            if not ref.endswith(PATH_EXT) or ref in tracked:
                continue
            if ref in allowed or ref.rstrip("/") in allowed:
                continue
            if not os.path.exists(os.path.join(ROOT, ref)):
                continue
            if subprocess.run(["git", "-C", ROOT, "check-ignore", "-q", ref],
                              capture_output=True).returncode == 0:
                continue
            found.setdefault(ref, []).append(rel)
    for ref, where in sorted(found.items()):
        note(f"{ref} exists on disk but is untracked; named in "
             f"{', '.join(sorted(where))}",
             "check_governance.py:207 resolve() uses os.path.exists, so A2 "
             "reads clean here and fails on a fresh clone")
    if not found:
        ok("every path named in a governed document is tracked, "
           f"or exempt ({len(allowed)} ALLOW_ABSENT entries honoured)")

    # The simpler, more general check, and the one that catches what the
    # reference scan above structurally cannot: work sitting in the tree that
    # nobody has decided about. tests/capture_rd11.js was untracked and named
    # only in .gitignore's own comment, so no scan of governed documents could
    # ever have reached it.
    undecided = [l[3:] for l in
                 git("status", "--porcelain", "--untracked-files=all"
                     ).splitlines() if l.startswith("?? ")]
    undecided = [p for p in undecided
                 if not re.match(r"(apply_.*\.py|.*\.bak)", os.path.basename(p))]
    for p in sorted(undecided):
        note(f"{p} is untracked and not ignored - commit it or ignore it",
             "DEPLOY_CHECKLIST.md step 11 - 'stage by path' means a file "
             "you forget is simply never staged, and nothing reports it")
    if not undecided:
        ok("no undecided files in the tree")


# --------------------------------------------------------------------------- #
# Seeded contradictions. The durable home for these is A3 - the fenced
# `json governance:facts` block in CLAUDE.md, which exists for precisely this
# and can forbid a string across every governed document at once. Each entry
# here is a candidate to migrate there and delete from this file.
CONTRADICTIONS = [{"probe": (c["probe_file"], c["probe_pattern"]), "doc": c["doc"],
                   "forbid": c["forbid"], "why": c["why"], "cite": c["cite"]}
                  for c in CFG["report.contradictions"]]   # sdlc.toml (CH0108)


def check_contradictions():
    section("5. Documents asserting a state the code has changed")
    hit = False
    for c in CONTRADICTIONS:
        rel, pat = c["probe"]
        if not re.search(pat, read(rel)):
            continue
        if c["forbid"] in read(c["doc"]):
            hit = True
            note(f"{c['doc']} still says \"{c['forbid'][:56]}...\" - {c['why']}",
                 c["cite"] + " (durable home: A3 facts block in CLAUDE.md)")
    if not hit:
        ok(f"{len(CONTRADICTIONS)} seeded contradiction(s), none present")


# --------------------------------------------------------------------------- #
def check_baseline():
    section("6. Design baseline")
    if not CFG["report.design_baseline"]:
        ok("no design baseline in sdlc.toml")
        return
    try:
        base = json.loads(read(CFG["report.design_baseline"]))
    except Exception:
        print("  (no readable baseline)")
        return
    src = read(CFG["report.design_checker"])
    bm = re.search(r"BLOCKING\s*=\s*\{([^}]*)\}", src)
    blocking = set(re.findall(r'"([^"]+)"', bm.group(1) if bm else ""))
    print(f"  BLOCKING = {sorted(blocking) or '(empty)'}")
    zeros = [k for k, v in base.items() if v == 0 and k not in blocking]
    for k in sorted(zeros):
        note(f"category '{k}' is at 0 but is not in BLOCKING",
             "CLAUDE.md, The design baseline - when a category reaches zero, move its "
             "key into BLOCKING and it can never come back")
    if not zeros:
        ok("no zeroed category outside BLOCKING")
    print(f"  recorded: " + ", ".join(f"{k}={v}" for k, v in base.items()))


# --------------------------------------------------------------------------- #
def check_leftovers():
    section("7. Transient files still on disk")
    # Checked on the filesystem, not via git: .gitignore hides both patterns,
    # so `git status` is silent about exactly the files the rule is about.
    found = []
    for dirpath, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs
                   if d not in (".git", "node_modules", "dist", ".claude")
                   and not kitconfig.other_repo(os.path.join(dirpath, d))]  # sdlc-kit #28
        for f in files:
            rel = os.path.relpath(os.path.join(dirpath, f), ROOT)
            if re.match(r"apply_.*\.py$", f) and not rel.startswith("docs/plans"):
                found.append((rel, "apply script"))
            elif ".bak" in f:
                found.append((rel, "backup"))
    # CB1: .claude is skipped above, so its backups are looked at here: each
    # set under .claude/.backups/, and any old-scheme .bak file elsewhere in
    # .claude (the one behind the Oct 23 deletion sat there unreported).
    sets = os.path.join(ROOT, ".claude", ".backups")
    if os.path.isdir(sets):
        found += [(os.path.relpath(os.path.join(sets, d), ROOT), "backup set")
                  for d in sorted(os.listdir(sets)) if d != ".DS_Store"]
    for dirpath, dirs, files in os.walk(os.path.join(ROOT, ".claude")):
        dirs[:] = [d for d in dirs if d not in (".backups", "worktrees")]
        found += [(os.path.relpath(os.path.join(dirpath, f), ROOT), "backup")
                  for f in files if ".bak" in f]
    if found:
        note(f"{len(found)} transient file(s) still on disk",
             "CLAUDE.md, Apply scripts - T0-T2 scripts are transient: run them and "
             "delete them. T3 scripts are committed to docs/plans/. Backups: "
             "tools/clean_backups, on its own line; promote.py runs it at step 20",
             [f"{rel}  ({kind})" for rel, kind in sorted(found)])
    if not found:
        ok("no apply scripts, backups or backup sets outside docs/plans/")


# --------------------------------------------------------------------------- #
def check_version():
    section("8. Version string")
    rx = re.escape(PREFIX) + r"(\d+\.\d+(?:\.\d+)?)"
    found = {f: sorted(set(re.findall(rx, read(f)))) for f in VERSION_FILES}
    width = max(len(f) for f in VERSION_FILES) + 1
    for f in VERSION_FILES:
        print(f"  {f + ':':<{width}} {found[f] or '(none found)'}")
    app = found[APP]
    if len(app) > 1:
        note(f"{APP} carries more than one version: {app}",
             "SDLC.md, Record-keeping - one version string per release")
    others = [f for f in VERSION_FILES[1:] if found[f]]
    for f in others:
        if app and found[f][0] != app[0]:
            note(f"{APP} says v{app[0]}, {f} header says v{found[f][0]}",
                 f"SDLC.md, Record-keeping - version string in {APP} (About section) AND "
                 f"the {f} header comment on a release")
    if app and others and all(found[f][0] == app[0] for f in others):
        ok(f"both say v{app[0]}" if len(others) == 1 else f"all {len(others) + 1} say v{app[0]}")
    elif app and len(VERSION_FILES) == 1:
        ok(f"v{app[0]}")


# --------------------------------------------------------------------------- #
def check_test_evidence():
    section("9. Last E2E run")
    p = os.path.join(ROOT, TESTS, "test-results", "results.json")
    if not os.path.exists(p):
        print("  no results.json - the suite has not run since the last wipe")
        print(f"    (Playwright clears {TESTS}/test-results/ at the start of"
              " every run)")
        return
    try:
        d = json.loads(open(p, encoding="utf-8").read())
    except Exception as e:
        print(f"  results.json unreadable: {e}")
        return
    meta = (d.get("config") or {}).get("metadata") or {}
    base = meta.get("baseURL")
    st = d.get("stats") or {}
    print(f"  ran against: {base or '(not recorded)'}")
    print(f"  expected={st.get('expected')} unexpected={st.get('unexpected')} "
          f"flaky={st.get('flaky')} skipped={st.get('skipped')}")
    if base is None:
        note("results.json does not record which environment it ran against",
             "the json reporter needs metadata: { baseURL } in "
             f"{TESTS}/playwright.config.js")
    if st.get("unexpected"):
        note(f"{st['unexpected']} test(s) failed in the last run",
             "DEPLOY_CHECKLIST.md:34 - red exits non-zero; classify it "
             "against tests/RUBRICS.md before promoting")
    elif base:
        ok("last run was green")


def check_receipt():
    """RR2 (17 Oct). tools/check_receipt.py used to run once, at the handoff,
    with its result in a chat line; a week of LATE and two missed files never
    reached this report. Run it here. Which receipt: --ticket <id> if given,
    else the newest .receipts/*.md by mtime, and say which. Reports only; the
    stop on FAIL lives in promote.py step 10."""
    section("10. Read receipt")
    scope = git("status", "--porcelain", "--", *SCOPE,
                f":(exclude){TESTS}/test-results", f":(exclude){TESTS}/playwright-report",
                f":(exclude){TESTS}/node_modules")
    under = " or ".join(f"{d}/" for d in SCOPE)
    scope = [l for l in scope.splitlines() if l.strip()]
    if not scope:
        print(f"  nothing uncommitted under {under}; no receipt needed")
        return
    ticket = None
    if "--ticket" in sys.argv:
        i = sys.argv.index("--ticket")
        ticket = sys.argv[i + 1] if i + 1 < len(sys.argv) else None
    if not ticket:
        rdir = os.path.join(ROOT, ".receipts")
        files = [f for f in os.listdir(rdir)] if os.path.isdir(rdir) else []
        files = [f for f in files if f.endswith(".md")]
        if not files:
            note(f"files changed under {under} but .receipts/ holds no receipt",
                 f".claude/skills/handoff/SKILL.md 3a - every edit under {under} "
                 "needs a receipt written before the edit")
            return
        files.sort(key=lambda f: os.path.getmtime(os.path.join(rdir, f)),
                   reverse=True)
        ticket = files[0][:-3]
        print(f"  newest receipt: .receipts/{files[0]}")
    try:
        p = subprocess.run([sys.executable, os.path.join(HERE, "check_receipt.py"),
                            ticket], capture_output=True, text=True, timeout=60)
    except Exception as e:  # noqa: BLE001
        note(f"receipt check could not run: {e}", "tools/check_receipt.py")
        return
    out = p.stdout + p.stderr
    result = next((l.strip() for l in out.splitlines()
                   if l.startswith("RECEIPT ")), None)
    timing = next((l.strip() for l in out.splitlines()
                   if l.startswith("TIMING:")), None)
    if not result or not timing:
        note("receipt check output could not be read",
             "tools/check_receipt.py - expected RECEIPT and TIMING lines")
        print("\n".join("          " + l for l in out.splitlines()[-6:]))
        return
    print(f"  {result}")
    print(f"  {timing}")
    if result.endswith("FAIL"):
        problems = [l.strip() for l in out.splitlines() if "problem:" in l]
        note(f"receipt FAIL for {ticket}: {len(problems)} problem(s)",
             ".claude/skills/handoff/SKILL.md 3a - a changed file not named, "
             "or a quoted line not in the file; promote.py step 10 stops here",
             problems[:8])
    elif "LATE" in timing:
        # CH0005: the reason written in the receipt rides as the item, and
        # promote.py step 10 asks the owner to accept it; without one, step 10 stops.
        reason = next((l[len("LATE REASON:"):].strip() for l in out.splitlines()
                       if l.startswith("LATE REASON:")), None)
        note(f"receipt LATE for {ticket}: written after at least one edit",
             ".claude/skills/handoff/SKILL.md 3a - a miss to disclose, not a "
             "pass to hide; the promote records whether it was accepted",
             [f"reason: {reason}"] if reason else [])
    else:
        ok(f"receipt {ticket} passes and was written before the edits")


def check_pending_migrations():
    """PR4 (23 Oct). promote.py step 14 records a migration answered "written,
    runs later" in docs/.migrations-pending.json. Flag each one on every run
    until a promote confirms it ran."""
    section("11. Migrations written, not yet run")
    p = os.path.join(ROOT, "docs", ".migrations-pending.json")
    if not os.path.exists(p):
        ok("no migration waiting to be run")
        return
    try:
        with open(p, encoding="utf-8") as f:
            items = json.load(f)
    except (ValueError, OSError) as e:
        note(f"docs/.migrations-pending.json cannot be read: {e}",
             "promote.py step 14 (PR4) writes it")
        return
    for it in items:
        note(f"{it.get('file')} written {it.get('written')} at {it.get('commit')}, "
             "not yet confirmed run on production",
             "promote.py step 14 (PR4) asks about it at every promote; "
             "SDLC.md - the migration runs promptly after the code")
    if not items:
        ok("no migration waiting to be run")


def check_restores():
    """RB1 (23 Oct). tools/restore_backup is allow-listed for Claude Code, so a
    restore no longer passes through the owner. Every run appends a line to
    .claude/restore.log; list each one that changed a file since the last
    promote (origin/main's commit time; all of them when there is no
    origin/main). Each must appear as a CORRECTION line in the handoff."""
    section("12. Restores since the last promote")
    p = os.path.join(ROOT, ".claude", "restore.log")
    if not os.path.exists(p):
        ok("no restore log")
        return
    ct = git("log", "-1", "--format=%ct", "origin/main")
    since = int(ct) if ct.isdigit() else 0
    recent, bad = [], 0
    with open(p, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if not line.strip():
                continue
            try:
                e = json.loads(line)
            except ValueError:
                bad += 1
                continue
            if e.get("files") and int(e.get("epoch", 0)) > since:
                recent.append(e)
    if bad:
        note(f"{bad} line(s) of .claude/restore.log cannot be read",
             "tools/restore_backup (RB1) writes one JSON line per run")
    for e in recent:
        note(f"restore_backup {e.get('time')}: {', '.join(e.get('files', []))} "
             f"from {', '.join(e.get('sets', []))}; why: {e.get('why')}",
             ".claude/skills/handoff/SKILL.md, Corrections - every "
             "tools/restore_backup run is a CORRECTION line in the handoff (RB1)")
    if not recent and not bad:
        ok("no restore since the last promote")


# RS1: tools that write or delete files. While an `allow` entry in
# .claude/settings.json names one, its own refusals are the permission
# boundary, so a change to its code is a permission change. Read-only tools
# stay out. Adding a write-capable tool is one line here.
WRITE_CAPABLE = tuple(CFG["report.write_capable"])   # sdlc.toml (CH0108)


def check_permissions():
    """RS1 (23 Oct). Claude Code's permissions are security surface 6 in
    tests/RUBRICS.md Part 2. Flag a change to .claude/settings.json, and to
    the code of any allow-listed tool in WRITE_CAPABLE, against origin/main
    (main when there is none). Section 13 is never one a handoff file may
    expect: promote.py step 10 prints its lines, asks the owner to confirm they
    reviewed them, and records the approval in the commit body (CH0003)."""
    section("13. Claude Code permissions")
    base = "origin/main" if git("rev-parse", "--verify", "-q", "origin/main") else "main"
    cite = ("tests/RUBRICS.md Part 2, surface 6 - the handoff's CHECKPOINTS "
            "take the Yes branch and work its checklist (RS1)")
    rel = ".claude/settings.json"
    old_txt, new_txt = git("show", f"{base}:{rel}"), read(rel).strip()
    try:
        old = json.loads(old_txt).get("permissions", {}) if old_txt else {}
        new = json.loads(new_txt).get("permissions", {}) if new_txt else {}
    except ValueError as e:
        note(f"{rel} cannot be parsed: {e}", cite)
        return
    flagged = False
    items = []
    for key in ("allow", "ask", "deny"):
        o, n = set(old.get(key, [])), set(new.get(key, []))
        items += [f"{key} + {e}" for e in sorted(n - o)]
        items += [f"{key} - {e}" for e in sorted(o - n)]
    if old_txt != new_txt and not items:
        items.append("changed outside allow/ask/deny (hooks or other settings)")
    if items:
        note(f"{rel} differs from {base}", cite, items)
        flagged = True
    allow = new.get("allow", [])
    for tool in WRITE_CAPABLE:
        if any(tool in e for e in allow) and git("diff", base, "--", tool):
            note(f"{tool} differs from {base}: an allow-listed tool that writes "
                 "files, so its code is the permission boundary", cite)
            flagged = True
    # sdlc-kit #27: when the kit is pinned inside the project, moving the pin
    # changes the code of every allow-listed tool that runs it, and a diff of
    # the tool's own path cannot show that. The code that runs is the kit's
    # checked-out commit, so that is compared with base's gitlink.
    kit = os.path.dirname(os.path.dirname(HERE))
    rel = os.path.relpath(kit, ROOT).replace(os.sep, "/")
    pinned = (not rel.startswith("..") and rel != "."
              and git("ls-files", "-s", "--", rel).startswith("160000"))
    if pinned and any(tool in e for tool in WRITE_CAPABLE for e in allow):
        old_pin = (git("ls-tree", base, "--", rel).split() or ["", "", ""])[2]
        new_pin = git("-C", rel, "rev-parse", "HEAD")
        if old_pin != new_pin:
            note(f"{rel} moved from {old_pin[:7] or 'nothing'} to {new_pin[:7]} since {base}: "
                 "it holds the code of allow-listed tools that write files", cite)
            flagged = True
    if not flagged:
        ok(f"no change to Claude Code's permissions since {base}")


# --------------------------------------------------------------------------- #
# CH0006: the Monday review triages the Inbox, so a row older than this sat
# through one untriaged. A review cadence, not something a user's data gives.
INBOX_TRIAGE_DAYS = 7
INBOX = re.compile(r"^## Inbox\n((?:(?!\||## )[^\n]*\n)*)((?:\|[^\n]*\n)+)", re.M)


def check_inbox():
    """CH0006. Each Inbox row in docs/BACKLOG.md raised more than
    INBOX_TRIAGE_DAYS ago, and each whose Raised date cannot be read."""
    section("14. Inbox")
    cite = ("CLAUDE.md, Before any code - anything not done lives in "
            "docs/BACKLOG.md; the Monday review triages the Inbox (CH0006)")
    if not os.path.exists(os.path.join(ROOT, BACKLOG)):
        ok(f"no {BACKLOG}; no Inbox to triage")
        return
    m = INBOX.search(read(BACKLOG))
    if not m:
        note("docs/BACKLOG.md has no Inbox table", cite)
        return
    today = datetime.date.today()
    rows = flagged = 0
    for line in m.group(2).splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if cells[0] == "ID" or set("".join(cells)) <= set("-: "):
            continue
        rows += 1
        try:
            raised = datetime.date.fromisoformat(cells[2])
        except (IndexError, ValueError):
            note(f"{cells[0]}: the Raised date cannot be read (YYYY-MM-DD)", cite)
            flagged += 1
            continue
        age = (today - raised).days
        if age > INBOX_TRIAGE_DAYS:
            note(f"{cells[0]} raised {raised}, {age} days untriaged", cite)
            flagged += 1
    if not flagged:
        ok(f"Inbox: {rows} row(s), none older than {INBOX_TRIAGE_DAYS} days")


def main():
    print(f"{CFG['project.name']} - pre-promote state report")
    print("=" * 50)
    print("Reports only. Exit code is always 0. Nothing here gates a deploy.")

    check_position()
    check_backlog()
    check_dangling_refs()
    check_contradictions()
    check_baseline()
    check_leftovers()
    check_version()
    check_test_evidence()
    check_receipt()
    check_pending_migrations()
    check_restores()
    check_permissions()
    check_inbox()

    print("\n" + "=" * 50)
    if FINDINGS:
        print(f"  {len(FINDINGS)} finding(s). None of them blocks anything.")
        print("  Each line above names the document that requires it, so the")
        print("  decision to fix or to defer is yours and is recorded.")
    else:
        print("  No findings.")
    print("\n  Not covered here, and not coverable by a tool:")
    print("    - step 6, the manual click-through. Every production crash so")
    print("      far has been a render error that only shows on the screen.")
    print("    - step 16, the real user doing the real action.")
    print("    - modal focus on a real phone: the iPhone project emulates")
    print("      Safari's tap-does-not-focus rule, it does not run it.")
    print("    - whether a claim in this report is true. It was produced by")
    print("      the same party making the claim (SDLC.md, on evidence).")
    if "--json" in sys.argv:
        # PR5: one machine-readable line for promote.py step 10 and apply scripts.
        print("FINDINGS_JSON " + json.dumps(
            [{"section": s, "msg": m, "items": i} for s, m, _c, i in FINDINGS]))
    sys.exit(0)


if __name__ == "__main__":
    main()
