#!/usr/bin/env python3
"""
ship.py - the ship step as one command (CH0079-TOOL-2611120926).
sdlc-kit: every path and name below comes from sdlc.toml (CH0108); its
defaults are neutral or blank, and the first project's values live in its
own sdlc.toml (tests/reference/smart-crm.sdlc.toml).

    python3 tools/ship.py <LEAD_ID> [CO_ID ...] [--version X.Y.Z | --no-version]

Readies a built ticket for promote.py: bumps the version when src/ changed,
moves the ticket's backlog row(s) from the Inbox or Up next to Shipped, and
writes .claude/handoff.json so step 11 is one Enter. Nothing is typed per
ticket; every value is read from a file that already exists:

  the plan      docs/plans/ticket-<LEAD_ID>-plan.md, four headings:
                  ## CHECKPOINTS      the CHECKPOINTS block (CH0116-TOOL-2612111131,
                                      CH0120-TOOL-2612121311): at least 3 distinct
                                      "<path>:<line>" references, each with its
                                      quote on its own line below it, found in
                                      that file within 2 lines of the line cited
                  ## Commit subject   one paragraph, begins with the lead ID
                  ## Shipped rows     "- <ID> | <text>" per ID, no other pipes
                  ## Follow-ups       "- TYPE AREA item" lines, or "none"
  the backlog   docs/BACKLOG.md, the row "| <ID> |" for each ID, found in
                the Inbox or Up next
  git           the build's changed files (modified tracked and untracked),
                which become the handoff's files with the ship's own edits
  the version   the release line in [version] file (and [version] also_in);
                bumped only when a [version] bump_dirs folder changed:
                DF and CH patch, EN minor (SDLC.md); --version overrides

It refuses, before any write, a receipt named with the full ID or missing
the APP_RELEASE line it bumps (CH0091-TOOL-2611181905), a missing heading, a
CHECKPOINTS block that is missing or whose quotes are not in their files, a Shipped row for an ID
not on the command line, a stray pipe, a backlog row absent or doubled, a
subject the two readers (tools/sync_backlog.py, promote.py) do not parse to
exactly the IDs given, and --no-version when src/ changed. After the edits
it checks that each file differs from before by exactly the intended lines,
re-runs the baselines, and writes the handoff. A failed check restores every
file from the backup it took first.

Body lifted from docs/plans/apply_df0014_ship.py (the tenth copy of the
same script); the constants that were typed per ticket are derived here.
Tests: tools/test_ship.py. Run from anywhere; it works in the repo root.
"""
import ast
import datetime
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import kitconfig  # noqa: E402
try:
    CFG = kitconfig.load()
except kitconfig.KitConfigError as e:
    sys.exit(f"ship.py: {e}")
ROOT = CFG.root
os.chdir(ROOT)

BACKUPS = Path(".claude/.backups")
PLANS = Path("docs/plans")
HANDOFF = Path(".claude/handoff.json")
BACKLOG = Path(CFG["backlog.file"])
APP = Path(CFG["version.file"])
VERSION_FILES = (APP, *(Path(f) for f in CFG["version.also_in"]))
BUMP_DIRS = tuple(d.rstrip("/") + "/" for d in CFG["version.bump_dirs"])
BACKLOG_TOOL = CFG["backlog.tool"]
PREFIX = CFG["version.prefix"]
ADOPTABLE = ("4", "7")
REVIEW = ("13",)
NOTICE = ("14",)
SHIPPED_ANCHOR = CFG["backlog.shipped_anchor"]
ID_RX = re.compile(r"^(DF|EN|CH)(\d{4})-([A-Z]+)-(\d{10})$")
RELEASE_RX = re.compile(re.escape(PREFIX) + r"(\d+)\.(\d+)\.(\d+)")
# Never part of a ship: the runner's output and root apply scripts (ignored
# anyway). A tracked .claude/ file rides along (CH0091-TOOL-2611181905).
NEVER_HANDOFF = re.compile(r"^(tests/test-results/|tests/playwright-report/|apply_[^/]*\.py$)")


def fail(m, undo=None):
    if undo:
        undo()
    print(f"\n[ABORTED] {m}\n  "
          + ("Everything restored." if undo else "No changes written."))
    sys.exit(1)


def run(*a, timeout=600):
    return subprocess.run(list(a), capture_output=True, text=True, timeout=timeout)


def gov():
    """(findings, blocking). The report has two shapes; read both."""
    out = run(sys.executable, str(HERE / "check_governance.py")).stdout
    if re.search(r"^\s*CLEAN\b", out, re.M):
        return 0, 0
    m = re.search(r"(\d+) finding\(s\); (\d+) blocking", out)
    if not m:
        fail("could not read the governance report.")
    return int(m.group(1)), int(m.group(2))


def drift():
    out = run(sys.executable, BACKLOG_TOOL).stdout
    m = re.search(r"CLEAN\D+(\d+) shipped entries", out)
    return (int(m.group(1)) if m else None), out


def static():
    p = run(sys.executable, str(HERE / "static_checks.py"))
    return p.returncode == 0 and "PASSED" in p.stdout, p.stdout


def receipt(tag):
    p = run(sys.executable, str(HERE / "check_receipt.py"), tag)
    ok = p.returncode == 0 and (f"RECEIPT {tag}: PASS" in p.stdout
                                or f"RECEIPT {tag}: n/a" in p.stdout)
    return ok, p.stdout


def porcelain():
    out = run("git", "--no-optional-locks", "status", "--porcelain",
              "--untracked-files=all").stdout
    return {ln for ln in out.splitlines() if ln.strip()}


def pattern(path, name):
    src = Path(path).read_text(encoding="utf-8")
    m = re.search(r"^" + name + r" = re\.compile\((r\".*?\")\)", src, re.M)
    return re.compile(ast.literal_eval(m.group(1))) if m else None


def findings():
    """Keys of pre_promote.py's FLAGs (PR5): one per item, else section|msg."""
    out = run(sys.executable, str(HERE / "pre_promote.py"), "--quiet", "--json").stdout
    line = next((l for l in out.splitlines() if l.startswith("FINDINGS_JSON ")), None)
    if line is None:
        raise RuntimeError("pre_promote.py printed no FINDINGS_JSON line")
    keys = []
    for f in json.loads(line[len("FINDINGS_JSON "):]):
        keys += ([f"{f['section']}|{i}" for i in f["items"]]
                 or [f"{f['section']}|{f['msg']}"])
    return keys


def expected_keys(before, after, files, tag=None):
    """The findings promote.py step 10 may pass (PR5): untracked-type ones
    (sections 4 and 7) that are new since `before` or name a file this commit
    carries, and (CH0091-TOOL-2611181905) a backup set named with this ticket's tag, made before
    the ship by its apply script or an earlier attempt; step 20 clears it.
    Every other finding stops step 10, even one that names a listed file."""
    out = []
    for k in after:
        sec, _, rest = k.partition("|")
        words = rest.split()
        path = words[0] if words else ""
        own_set = sec == "7" and tag and path.startswith(f".claude/.backups/{tag}-")
        if sec in ADOPTABLE and (k not in before or path in files or own_set):
            out.append(k)
    return out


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
        "sync_backlog_template", BACKLOG_TOOL)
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
        fail(f"{HANDOFF} names this HEAD: a handoff from another ship is pending.")
    HANDOFF.replace(HANDOFF.with_name("handoff.last.json"))
    print(f"[ok] Retired a stale {HANDOFF} (it named another HEAD) as handoff.last.json.")


# ------------------------------------------------------------------ inputs
def parse_args(argv):
    ids, version, no_version = [], None, False
    it = iter(argv)
    for a in it:
        if a == "--version":
            version = next(it, None)
            if not version or not re.fullmatch(r"\d+\.\d+\.\d+", version):
                fail("--version wants X.Y.Z")
        elif a == "--no-version":
            no_version = True
        elif a in ("-h", "--help"):
            print(__doc__)
            sys.exit(0)
        elif ID_RX.match(a):
            ids.append(a)
        else:
            fail(f"not a ticket ID: {a!r} (TYPE0000-AREA-YYMMDDhhmm)")
    if not ids:
        fail(f"usage: {kitconfig.command('ship', CFG)} <LEAD_ID> [CO_ID ...] [--version X.Y.Z | --no-version]")
    if len(set(ids)) != len(ids):
        fail("an ID is given twice.")
    if version and no_version:
        fail("--version and --no-version together make no sense.")
    return ids, version, no_version


def section(text, heading):
    """The body under '## <heading>' up to the next '## ' or the end; None if absent."""
    m = re.search(r"^## " + re.escape(heading) + r"[ \t]*\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    return m.group(1).strip() if m else None


CHECKPOINT_REF = re.compile(r"^\s+(\S+?):(\d+)\s+\S")
CHECKPOINT_QUOTE = re.compile(r'"([^"]+)"')
CHECKPOINT_MIN = 3      # CLAUDE.md's three rubric decisions: test, security, accessibility
CHECKPOINT_BELOW = 2    # a reference's quote is on one of the next two lines, before the next reference
CHECKPOINT_WINDOW = 2   # and starts within this many lines of the line the reference cites


def parse_checkpoints(body):
    """CH0120-TOOL-2612121311 (D2): the CHECKPOINTS block's references, each as
    (path, line, quote or None). A quote is read only from the lines below its
    reference, at most CHECKPOINT_BELOW of them and never past the next reference;
    the reference line itself is the decision, so a '"' there is never its quote.
    Returns None when the block has no 'CHECKPOINTS' line."""
    lines = body.splitlines()
    if not any(ln.strip() == "CHECKPOINTS" for ln in lines):
        return None
    refs = []
    for i, ln in enumerate(lines):
        m = CHECKPOINT_REF.match(ln)
        if not m:
            continue
        quote = None
        for below in lines[i + 1:i + 1 + CHECKPOINT_BELOW]:
            if CHECKPOINT_REF.match(below):
                break
            q = CHECKPOINT_QUOTE.search(below)
            if q:
                quote = q.group(1)
                break
        refs.append((m.group(1), int(m.group(2)), quote))
    return refs


def _even(s):
    return " ".join(s.split())


def _quote_starts(flines, q):
    """Every line (1-based) where an occurrence of the evened quote q starts.
    The file's lines are evened and joined with single spaces, so a quote may
    wrap across any number of lines; each occurrence is found, overlapping ones
    included, and mapped back to the line its first character is on."""
    parts, offsets, pos = [], [], 0
    for i, line in enumerate(flines, 1):
        e = _even(line)
        if not e:
            continue
        offsets.append((pos, i))
        parts.append(e)
        pos += len(e) + 1
    text, found, k = " ".join(parts), set(), -1
    while True:
        k = text.find(q, k + 1)
        if k == -1 or not q:
            return sorted(found)
        found.add(max(i for p, i in offsets if p <= k))


def check_checkpoints(text, plan):
    """CH0116-TOOL-2612111131 (D5 c), tightened by CH0120-TOOL-2612121311 (D2):
    the plan carries the CHECKPOINTS block before the ship, and its quotes are
    real. At least CHECKPOINT_MIN distinct '<path>:<line>' references; each has
    its own quote (parse_checkpoints); the file is inside the project; the line
    exists; the quote, whitespace evened out, starts within CHECKPOINT_WINDOW
    lines of the cited line. The quote is what cannot be written from memory
    (CLAUDE.md, CHECKPOINTS), so the ship checks it rather than trusting it."""
    body = section(text, "CHECKPOINTS")
    why = "write it into the plan before the ship (CLAUDE.md, CHECKPOINTS)"
    if not body:
        fail(f"{plan} has no CHECKPOINTS block under '## CHECKPOINTS'; {why}.")
    refs = parse_checkpoints(body)
    if refs is None:
        fail(f"{plan}: '## CHECKPOINTS' holds no 'CHECKPOINTS' block line; {why}.")
    if len(refs) < CHECKPOINT_MIN:
        fail(f"{plan}: the CHECKPOINTS block has {len(refs)} '<path>:<line>' line(s); "
             f"it needs at least {CHECKPOINT_MIN} (test, security, accessibility).")
    distinct = {(p, n) for p, n, _ in refs}
    if len(distinct) < CHECKPOINT_MIN:
        fail(f"{plan}: the CHECKPOINTS block has {len(refs)} '<path>:<line>' lines but only {len(distinct)} "
             f"different one(s); it needs at least {CHECKPOINT_MIN} different references (test, security, accessibility).")
    root = Path(ROOT).resolve()
    for path, n, quote in refs:
        f = (root / path).resolve()
        if root not in f.parents or not f.is_file():
            fail(f"CHECKPOINTS cites {path}:{n}, which is not a file in this project.")
        flines = f.read_text(encoding="utf-8", errors="replace").splitlines()
        if not 1 <= n <= len(flines):
            fail(f"CHECKPOINTS cites {path}:{n}; {path} has {len(flines)} lines.")
        if quote is None:
            fail(f"CHECKPOINTS cites {path}:{n} with no quoted sentence on the lines below it "
                 "(the quote goes on its own line under the reference).")
        starts = _quote_starts(flines, _even(quote))
        if any(abs(k - n) <= CHECKPOINT_WINDOW for k in starts):
            continue
        if not starts:
            fail(f"CHECKPOINTS quotes {path}:{n} as {quote[:60]!r}, which is not in {path}.")
        found = min(starts, key=lambda k: abs(k - n))
        fail(f"CHECKPOINTS quotes {path}:{n} as {quote[:60]!r}, found at line {found}, more than "
             f"{CHECKPOINT_WINDOW} lines from {n}: cite line {found}.")


def read_plan(ids):
    lead = ids[0]
    plan = PLANS / f"ticket-{lead}-plan.md"
    if not plan.is_file():
        fail(f"{plan} is missing: the plan is the ship's input.")
    text = plan.read_text(encoding="utf-8")
    subject = section(text, "Commit subject")
    rows_s = section(text, "Shipped rows")
    fu_s = section(text, "Follow-ups")
    missing = [h for h, v in (("Commit subject", subject), ("Shipped rows", rows_s),
                              ("Follow-ups", fu_s)) if v is None]
    if missing:
        fail(f"{plan} lacks the heading(s) {missing}; a ship reads them (CH0079).")
    check_checkpoints(text, plan)
    subject = " ".join(subject.split())
    if not subject.startswith(lead):
        fail(f"the Commit subject must begin with {lead}; it begins {subject[:40]!r}.")
    rows = {}
    for ln in rows_s.splitlines():
        ln = ln.strip()
        if not ln:
            continue
        m = re.match(r"^-\s*([A-Z]{2}\d{4}-[A-Z]+-\d{10})\s*\|\s*(.+?)\s*$", ln)
        if not m:
            fail(f"Shipped rows: not '- <ID> | <text>': {ln[:80]!r}")
        rid, body = m.group(1), m.group(2)
        if rid not in ids:
            fail(f"Shipped rows name {rid}, which is not an ID of this ship ({ids}).")
        if rid in rows:
            fail(f"Shipped rows name {rid} twice.")
        if "|" in body:
            fail(f"the Shipped row for {rid} holds a stray pipe.")
        rows[rid] = " ".join(body.split())
    for rid in ids:
        if rid not in rows:
            fail(f"no Shipped row for {rid} under '## Shipped rows'.")
    followups = []
    if fu_s.strip().lower() not in ("none", "- none", "none."):
        for ln in fu_s.splitlines():
            ln = ln.strip()
            if not ln:
                continue
            m = re.match(r"^-\s*(DF|EN|CH)\s+([A-Z]+)\s+(.+)$", ln)
            if not m:
                fail(f"Follow-ups: not '- TYPE AREA item' or 'none': {ln[:80]!r}")
            followups.append({"type": m.group(1), "area": m.group(2), "item": m.group(3)})
    return plan.as_posix(), subject, rows, followups


def backlog_rows(bl, ids):
    """The open row for each ID, between '## Inbox' and '## Shipped' or between
    '## Next' and '## Parked and withdrawn' (Up next lives there)."""
    out = {}
    for rid in ids:
        key = f"| {rid} |"
        lines = [ln for ln in bl.splitlines(True) if ln.startswith(key)]
        if len(lines) != 1:
            fail(f"the backlog holds {len(lines)} row(s) starting '{key}'; expected one open row.")
        shipped = bl[bl.index("## Shipped"):bl.index("## Next")]
        if lines[0] in shipped:
            fail(f"{rid} is already in the Shipped table.")
        out[rid] = lines[0]
    return out


def build_files():
    """What the build changed: modified tracked files and untracked files,
    less what never ships. A tracked .claude/ file the ticket changed rides
    along; an untracked one under .claude/ refuses (CH0091-TOOL-2611181905)."""
    files = []
    for ln in sorted(porcelain()):
        rel = ln[3:]
        if NEVER_HANDOFF.match(rel):
            continue
        if rel.startswith(".claude/") and ln.startswith("??"):
            fail(f"{rel} is untracked under .claude/: commit it by hand, or ignore it.")
        files.append(rel)
    return files


def check_receipt_inputs(lead, tag, release):
    """CH0091-TOOL-2611181905: the two receipt mistakes check_receipt.py reports only once a
    write has happened. ship.py reads .receipts/<tag>.md, never the full ID;
    and on a version bump the APP_RELEASE line is a changed line the receipt
    must quote, so it is checked here, before the bump."""
    d = Path(".receipts")
    if not (d / f"{tag}.md").exists() and (d / f"{lead}.md").exists():
        fail(f"the receipt is .receipts/{lead}.md; ship.py reads .receipts/{tag}.md. "
             f"Rename it:\n  cd {CFG['project.workspace']} && mv .receipts/{lead}.md .receipts/{tag}.md")
    rp = d / f"{tag}.md"
    if release is None or not rp.exists():
        return
    line = next((l for l in APP.read_text(encoding="utf-8").splitlines() if release in l), None)
    if line and " ".join(line.split()) not in " ".join(rp.read_text(encoding="utf-8").split()):
        fail(f"{rp} does not quote the APP_RELEASE line this ship bumps. Add it, copied from "
             f"{APP}:\n  {line.strip()}")


def current_version():
    m = RELEASE_RX.search(APP.read_text(encoding="utf-8"))
    if not m:
        fail(f"no '{PREFIX}X.Y.Z' in {APP}.")
    return ".".join(m.groups())


def next_version(cur, lead):
    a, b, c = (int(x) for x in cur.split("."))
    return f"{a}.{b + 1}.0" if lead.startswith("EN") else f"{a}.{b}.{c + 1}"


# -------------------------------------------------------------------- main
def main(argv=None):
    ids, forced, no_version = parse_args(sys.argv[1:] if argv is None else argv)
    lead = ids[0]
    tag = lead.split("-")[0].lower()
    branch = run("git", "--no-optional-locks", "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    if branch != "dev":
        fail(f"on '{branch}', expected 'dev'.")
    retire_stale_handoff()

    plan, subject, rows_in, followups = read_plan(ids)
    if not BACKLOG_TOOL or not SHIPPED_ANCHOR:
        fail("ship.py moves backlog rows: sdlc.toml needs [backlog] tool and shipped_anchor "
             "(until P2 moves the backlog to GitHub Issues).")
    rx, px = pattern(BACKLOG_TOOL, "TICKET"), pattern(HERE / "promote.py", "TICKET")
    if rx is None or px is None:
        fail("could not read TICKET from sync_backlog.py or promote.py.")
    read_ids = [m if isinstance(m, str) else m[0] for m in rx.findall(subject)]
    if read_ids != ids:
        fail(f"sync_backlog.py reads the subject as {read_ids}, expected {ids}.\n  "
             "Co-shipped IDs follow a '; ' in the subject.")
    if [m.group(1) for m in [px.match(subject)] if m] != [lead]:
        fail(f"promote.py does not read the subject as {lead}.")
    try:
        check_followups(followups)
    except ValueError as e:
        fail(str(e))

    bl = BACKLOG.read_text(encoding="utf-8")
    rows_out = backlog_rows(bl, ids)
    if bl.count(SHIPPED_ANCHOR) != 1:
        fail("the Shipped table's end anchor is not there exactly once.")

    files = build_files()
    if plan not in files and run("git", "ls-files", "--error-unmatch", "--", plan).returncode == 0:
        pass  # a plan committed earlier (approved and pushed) is fine
    src_changed = any(f.startswith(BUMP_DIRS) for f in files)
    cur = current_version()
    if forced:
        new_v = forced
    elif src_changed and no_version:
        fail(f"{', '.join(BUMP_DIRS)} changed ({[f for f in files if f.startswith(BUMP_DIRS)]}); promote.py "
             "refuses a src/ commit at the current version. Drop --no-version or give --version.")
    elif src_changed:
        new_v = next_version(cur, lead)
    else:
        new_v = None
    if new_v == cur:
        fail(f"--version {new_v} equals the current version.")
    old_rel, new_rel = f"{PREFIX}{cur}", (f"{PREFIX}{new_v}" if new_v else None)
    if new_rel:
        for p in VERSION_FILES:
            c = p.read_text(encoding="utf-8").count(old_rel)
            if c != 1:
                fail(f"{p}: {old_rel!r} expected once, found {c}.")
    check_receipt_inputs(lead, tag, old_rel if new_rel else None)
    print(f"[ok] Inputs: plan {plan}; IDs {ids}; subject read as {read_ids} by both readers;\n"
          f"     {len(rows_out)} open row(s) found; build files {files or '(none)'};\n"
          f"     version {cur} -> {new_v or 'unchanged (no src/ change)'}; "
          f"{len(followups)} follow-up(s). Nothing written yet.")

    paths = [BACKLOG.as_posix()] + ([v.as_posix() for v in VERSION_FILES] if new_rel else [])
    old = {p: Path(p).read_text(encoding="utf-8") for p in paths}
    new = dict(old)
    nb = bl
    for r in rows_out.values():
        nb = nb.replace(r, "", 1)
    shipped_rows = "".join(f"| {rid} | {rows_in[rid]} | hash pending |\n" for rid in ids)
    head, _, tail = SHIPPED_ANCHOR.partition("\n\n")
    nb = nb.replace(SHIPPED_ANCHOR, head + "\n" + shipped_rows + "\n" + tail, 1)
    new[BACKLOG.as_posix()] = nb
    if new_rel:
        for p in VERSION_FILES:
            new[p.as_posix()] = old[p.as_posix()].replace(old_rel, new_rel, 1)
    # Exactly the intended difference, line for line.
    removed = sorted(set(old[BACKLOG.as_posix()].splitlines()) - set(nb.splitlines()))
    added = sorted(set(nb.splitlines()) - set(old[BACKLOG.as_posix()].splitlines()))
    if removed != sorted(r.rstrip("\n") for r in rows_out.values()) or added != sorted(shipped_rows.splitlines()):
        fail("the backlog edit is not exactly the rows out and the rows in.")
    for rid in ids:
        if nb.count(f"| {rid} |") != 1:
            fail(f"{rid} would appear {nb.count(f'| {rid} |')} time(s) after the edit.")
    if new_rel:
        for p in VERSION_FILES:
            d = [(a, b) for a, b in zip(old[p.as_posix()].splitlines(), new[p.as_posix()].splitlines()) if a != b]
            if len(d) != 1 or new_rel not in d[0][1]:
                fail(f"{p}: the version edit changes more than one line.")

    before_tree = porcelain()
    f0, b0 = gov()
    n0, d0 = drift()
    if n0 is None:
        fail("the backlog drift report is not CLEAN before the change.\n" + d0[-600:])
    s0, s0_out = static()
    if not s0:
        fail("static_checks.py does not pass BEFORE this change.\n" + s0_out[-600:])
    r0, r0_out = receipt(tag)
    if not r0:
        fail(f"check_receipt.py {tag} does not pass BEFORE this change.\n" + r0_out[-600:])
    try:
        before = findings()
    except RuntimeError as e:
        fail(str(e))
    print(f"[ok] Baselines: governance {f0} finding(s), {b0} blocking; backlog CLEAN with "
          f"{n0} entries; static_checks PASSED; receipt PASS; {len(before)} state-report finding(s).")

    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    bdir = BACKUPS / f"{tag}-{stamp}"
    if bdir.exists():
        fail(f"{bdir} already exists.")
    if run("git", "check-ignore", "-q", str(bdir / "x")).returncode != 0:
        fail(".claude/.backups/ is not git-ignored.")

    def undo():
        for p in paths:
            Path(p).write_text(old[p], encoding="utf-8")
        if bdir.is_dir():
            shutil.rmtree(bdir)

    for p in paths:
        dst = bdir / p
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(old[p], encoding="utf-8")
        if dst.read_text(encoding="utf-8") != old[p]:
            fail(f"the backup of {p} does not match.", undo)
    print(f"[ok] Backup: {bdir}/ ({len(paths)} files, ignored)")

    for p in paths:
        Path(p).write_text(new[p], encoding="utf-8")
    for p in paths:
        if Path(p).read_text(encoding="utf-8") != new[p]:
            fail(f"{p} on disk is not what was written.", undo)
    after_tree = porcelain()
    want = before_tree | {f" M {p}" for p in paths}
    if after_tree != want:
        fail("working tree changed beyond the expected files: " + str(sorted(after_tree ^ want)), undo)
    print(f"[ok] Working tree: {len(paths)} file(s) edited, nothing else moved.")

    f1, b1 = gov()
    if b1 > b0 or f1 > f0:
        fail(f"governance went {f0} -> {f1} finding(s), {b0} -> {b1} blocking.", undo)
    n1, d1 = drift()
    if n1 != n0 + len(ids):
        fail(f"backlog drift went {n0} -> {n1}, expected {n0 + len(ids)}.\n" + d1[-600:], undo)
    s1, s1_out = static()
    if not s1:
        fail("static_checks.py passed before and fails now.\n" + s1_out[-800:], undo)
    r1, r1_out = receipt(tag)
    if not r1:
        fail(f"check_receipt.py {tag} passed before and fails now.\n" + r1_out[-800:], undo)
    pp = run(sys.executable, str(HERE / "pre_promote.py")).stdout
    sec8 = pp[pp.index("8. Version string"):pp.index("9. Last E2E")]
    shown = new_v or cur
    if sec8.count(f"['{shown}']") != len(VERSION_FILES) or "FLAG" in sec8:
        fail(f"pre_promote.py section 8 does not show {shown} in {'both files' if len(VERSION_FILES) == 2 else 'every version file'}:\n" + sec8, undo)
    print(f"[ok] Governance {f0} -> {f1}; backlog CLEAN, {n0} -> {n1} entries; static_checks "
          f"PASSED; receipt PASS; section 8 shows {shown} in {' and '.join(map(str, VERSION_FILES))}.")

    handoff_files = sorted(set(files) | set(paths))
    finish(lead, handoff_files, subject, before, undo, followups, plan)
    print(f"\nApplied. Nothing is committed. NEXT: {kitconfig.command('promote', CFG)}")
    print("  Step 11 shows the files and the message from the handoff: one Enter.")
    print(f"  Step 17 fills the hash for {', '.join(ids)}"
          + (f" and files {len(followups)} follow-up(s)." if followups else "; no follow-ups declared."))
    print("\nCLEANUP: promote.py runs it at step 20. By hand, after the promote, as a line of its own:")
    print(f"  {kitconfig.command('clean_backups', CFG)}")


def finish(ticket, files, message, before, undo, followups, plan):
    """Last step (PR5): print the diff and write .claude/handoff.json for
    promote.py. A failure reverts the edits."""
    try:
        tracked = [f for f in files if run("git", "ls-files", "--error-unmatch", "--", f).returncode == 0]
        if tracked:
            print("\n" + run("git", "--no-pager", "diff", "--stat", "--", *tracked).stdout.rstrip())
            print("\n" + run("git", "--no-pager", "diff", "--", *map(str, VERSION_FILES[1:]),
                              BACKLOG.as_posix()).stdout.rstrip())
        for f in files:
            if f not in tracked:
                n = len(Path(f).read_text(encoding="utf-8", errors="replace").splitlines())
                print(f"  new: {f} ({n} lines)")
        after = findings()
        exp = expected_keys(before, after, files, ticket.split("-")[0].lower())
        caused = [k for k in after if k not in before and k not in exp and k.partition("|")[0] not in NOTICE]
        review = [k for k in caused if k.partition("|")[0] in REVIEW]
        broken = [k for k in caused if k not in review]
        if broken:
            raise RuntimeError("this change causes finding(s) that mean something is broken: "
                               + "; ".join(k[:120] for k in broken))
        h = {"ticket": ticket, "script": f"tools/ship.py (plan: {plan})",
             "written": datetime.datetime.now().isoformat(timespec="seconds"),
             "head": run("git", "rev-parse", "HEAD").stdout.strip(),
             "files": {f: sha256(f) for f in files},
             "message": message,
             "expected": exp,
             "followups": check_followups(followups)}
        HANDOFF.write_text(json.dumps(h, indent=2) + "\n", encoding="utf-8")
    except Exception as e:  # noqa: BLE001 - anything here means: put it back
        fail(f"finish failed ({e}).", undo)
    print(f"\n[ok] {HANDOFF} written for promote.py ({len(h['expected'])} expected finding(s)).")
    if review:
        print("\nREVIEW: step 10 will show these and ask you to confirm you reviewed them (PR5b, CH0003):")
        print("\n".join("  " + k[:150] for k in review))


if __name__ == "__main__":
    main()
