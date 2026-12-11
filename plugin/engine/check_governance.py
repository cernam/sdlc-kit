#!/usr/bin/env python3
"""
check_governance.py — governing-document integrity
(sdlc-kit: the project root and the allow-absent list come from sdlc.toml.)

G3 of docs/archive/AGENTIC-SDLC-SPEC.md. Report-only, on the same ratchet as
check_design_system.py: findings are warnings until a category's count reaches
zero, then its key moves into BLOCKING and can never come back.

WHY THIS EXISTS
---------------
The Sep 30 audit found six false statements across the governing documents. Four
of the six were found by a mechanical assertion, not by reading — including both
of the dangerous ones:

  - SDLC-PLAYBOOK 3.2 told Claude to write .test.mjs files and run a Node unit
    runner. Neither exists. An agent obeying it writes test files nothing runs,
    sees no failures, and reports done. It sat in the LIVE half of the document
    and had been read past repeatedly.
  - SP1's design doc claimed its work was unbuilt five days after all five
    increments shipped, and was one increment away from being frozen with that
    falsehood made permanent.

Reading a document carefully does not verify it. For an agent, a confidently
wrong document is worse than no document, because the agent obeys it.

THE THREE ASSERTIONS
--------------------
A1  refs       every .md a governed doc names resolves
A2  tools      every script/config a governed doc names exists
A4  structure  every doc declares its layer; exactly one gate authority;
               every enforcer resolves; no frozen doc has changed

A3, the single-answer fact registry, is G4. It needs a fenced block in
CLAUDE.md that does not exist yet, and it is the assertion that makes a
contradiction structurally unrepeatable rather than fixed once.

SCOPE, AND WHY IT IS NARROWER THAN IT LOOKS
-------------------------------------------
A1 and A2 apply to Layers 0-5 only. A document whose job is to record history
or specify future work necessarily names things that do not exist:

  - Layer 6 evidence describes the code as it was, including files since gone.
  - docs/plans/ apply scripts must quote the text they replace, so every script
    contains the strings its own increment deleted.
  - docs/archive/AGENTIC-SDLC-SPEC.md quotes the removed fossils in 1 as its motivating
    example, and its fact registry must literally contain the patterns it
    forbids.

That last one is the proof the exemption is structural rather than a
convenience. AGENTIC-SDLC-SPEC.md 5.1 states the rule and its corollary: a
Layer 0-5 document must not name a removed tool even to explain that it was
removed, because a grep cannot distinguish a historical note from a live claim.
Describe it instead and let git log hold the name.

(5.1 says "Layers 1-5". Layer 0 was added in G2c, after that sentence was
written. This checker includes Layer 0 — a dangling path in the README misleads
a newcomer just as effectively — and the spec's wording should be brought into
line in G4.)

HOW A REFERENCE RESOLVES
------------------------
In order: relative to the repo root; relative to the citing document's own
directory; then, if the reference has no slash, by unique basename among tracked
files. That last rule matters. The documents refer to files such as
`static_checks.py`, `build.py` and `styles.css` as bare names constantly, and
demanding full paths everywhere would mean rewriting a great deal of readable
prose to satisfy a tool. Basename resolution tolerates the shorthand while still
catching a name that matches nothing.

Usage:
    python3 tools/check_governance.py                 full report
    python3 tools/check_governance.py --write-baseline record frozen hashes
"""
import hashlib
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import kitconfig  # noqa: E402
try:
    _CFG = kitconfig.load()
except kitconfig.KitConfigError as e:
    sys.exit(f"check_governance.py: {e}")
ROOT = str(_CFG.root)
BASELINE = os.path.join(ROOT, "docs", ".governance-baseline.json")

# Report-only, and intended to stay that way.
#
# `build.py --deploy` gates on static_checks and has no override. A BLOCKING
# governance finding therefore sits between a production deploy and a fix for
# the real user, a missing layer marker or a reference that stopped resolving would
# refuse the deploy. Documentation hygiene is not a release blocker.
#
# These assertions earn their place by reporting. They found six false
# statements on Sep 30, including a build rule that told an agent to write the
# opposite of house style, and they cost 0.08s. None of that required them to
# block anything.
#
# Briefly promoted to blocking in G4 and reverted the same day, once it was
# clear the next step would have been adding an override to escape them. Needing
# an escape hatch is the signal that enforcement went a layer too far.
BLOCKING = set()

MARKER = re.compile(
    r"<!--\s*governance:\s*layer=(\d+)\s+role=([A-Z]+)\s+enforcer=(\S+?)\s*-->")
SPAN = re.compile(r"`([^`\n]+)`")

# Canonical layer names. A marker whose role disagrees is a structural fault:
# the layer number and the role must not be able to drift apart.
LAYERS = {0: "ORIENTATION", 1: "CONTRACT", 2: "POLICY", 3: "EXECUTION",
          4: "METHOD", 5: "STANDARD", 6: "EVIDENCE"}

# An enforcer may name a real path or use one of these.
RESERVED = {"pending", "self", "none", "frozen", "rubric"}

# Directories whose .md files are not governance and need no marker.
EXEMPT_DIRS = ("docs/tickets/", "docs/plans/", "docs/archive/", ".receipts/", "tests/test-results/", "tests/playwright-report/",
               ".claude/", "node_modules/")

# Individual files exempt from A1/A2. Empty since the specification was
# archived: docs/archive/ is exempt as a directory, above.
EXEMPT_FILES = ()

PATH_EXT = {".md", ".py", ".sh", ".json", ".toml", ".css", ".jsx", ".js",
            ".sql", ".txt", ".html", ".yml", ".yaml"}

# Paths that are correctly absent. Each needs a reason, and the reason is
# checked by a human at review time, not by this tool.
ALLOW_ABSENT = _CFG["governance.allow_absent"]   # {path: reason}, sdlc.toml [governance.allow_absent]


def tracked():
    """Files git knows about. Used for basename resolution."""
    try:
        out = subprocess.run(["git", "-C", ROOT, "--no-optional-locks",
                              "ls-files"], capture_output=True, text=True,
                             timeout=30)
        return [l for l in out.stdout.splitlines() if l]
    except Exception:
        return []


def md_files():
    """Every .md in the repo, repo-relative, minus noise."""
    found = []
    for base, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in
                   (".git", "node_modules", "__pycache__",
                    ".backups")  # CB1: backup copies, never governance
                   and not kitconfig.other_repo(os.path.join(base, d))]  # sdlc-kit #28
        for f in files:
            if not f.endswith(".md") or ".bak" in f:
                continue
            rel = os.path.relpath(os.path.join(base, f), ROOT)
            found.append(rel.replace(os.sep, "/"))
    return sorted(found)


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
        return fh.read()


def sha(rel):
    return hashlib.sha256(read(rel).encode("utf-8")).hexdigest()[:16]


def looks_like_path(s):
    if " " in s or len(s) > 90 or "://" in s:
        return False
    if not re.fullmatch(r"[\w./@-]+", s):
        return False
    if s.endswith("/"):
        return True
    return os.path.splitext(s)[1] in PATH_EXT


def scan():
    """Parse every .md, returning {rel: (layer, role, enforcer) or None}."""
    docs = {}
    for rel in md_files():
        m = MARKER.search(read(rel))
        docs[rel] = ((int(m.group(1)), m.group(2), m.group(3))
                     if m else None)
    return docs


def resolve(ref, citing_rel, all_tracked):
    """Does `ref`, cited by `citing_rel`, point at something real?

    Root-relative, then relative to the citing file's own directory, then by
    unique basename. Returns (ok, how).
    """
    clean = ref.rstrip("/")
    # A reference to the repository's own folder. The README's directory tree
    # is rooted at it and tells the reader to cd into it, so it names the repo
    # rather than a path inside it. Checking it against the tree would always
    # fail, and allowlisting the literal name would go stale on a rename.
    if clean == os.path.basename(ROOT):
        return True, "repo-root"
    if os.path.exists(os.path.join(ROOT, clean)):
        return True, "root"
    near = os.path.join(os.path.dirname(citing_rel), clean)
    if os.path.exists(os.path.join(ROOT, near)):
        return True, "relative"
    if "/" not in clean:
        hits = [t for t in all_tracked if os.path.basename(t) == clean]
        if len(hits) == 1:
            return True, "basename"
        if len(hits) > 1:
            return True, f"basename x{len(hits)}"
    if ref in ALLOW_ABSENT or clean in ALLOW_ABSENT:
        return True, "allowed-absent"
    return False, "missing"


def audit():
    """Run the three assertions. Returns (findings, notes, stats)."""
    docs = scan()
    all_tracked = tracked()
    findings = {"refs": [], "tools": [], "structure": [], "facts": []}
    notes = []

    # ---------- A4: structure ----------
    governed = {}
    for rel, mark in docs.items():
        if any(rel.startswith(d) for d in EXEMPT_DIRS):
            continue
        if mark is None:
            findings["structure"].append(
                f"{rel} has no governance marker. Every governing document "
                f"must declare its layer; add "
                f"<!-- governance: layer=N role=ROLE enforcer=X -->")
            continue
        governed[rel] = mark

    for rel, (layer, role, enf) in sorted(governed.items()):
        if read(rel).count("<!-- governance:") != 1:
            findings["structure"].append(
                f"{rel} has more than one governance marker.")
        if layer not in LAYERS:
            findings["structure"].append(
                f"{rel} declares layer={layer}, which is not 0-6.")
        elif LAYERS[layer] != role:
            findings["structure"].append(
                f"{rel} declares layer={layer} role={role}, but layer {layer} "
                f"is {LAYERS[layer]}. The number and the role must agree.")
        if enf not in RESERVED:
            ok, _how = resolve(enf, rel, all_tracked)
            if not ok:
                findings["structure"].append(
                    f"{rel} names enforcer '{enf}', which does not exist. "
                    f"Use 'pending' until it is built — naming an unbuilt tool "
                    f"is the defect G1 removed.")

    # exactly one gate authority. Two is how the playbook and the checklist
    # drifted apart in the first place.
    authorities = sorted(r for r, (l, _r, _e) in governed.items() if l == 3)
    if len(authorities) != 1:
        findings["structure"].append(
            f"expected exactly 1 Layer 3 gate authority, found "
            f"{len(authorities)}: {', '.join(authorities) or 'none'}. "
            f"Two authorities means a reader picks one.")

    # ---------- frozen documents ----------
    frozen = sorted(r for r, (l, _r, _e) in governed.items() if l == 6)
    base = {}
    if os.path.exists(BASELINE):
        try:
            with open(BASELINE) as fh:
                base = json.load(fh).get("frozen", {})
        except Exception as e:
            notes.append(f"frozen baseline unreadable ({type(e).__name__})")
    if base:
        for rel in frozen:
            if rel not in base:
                findings["structure"].append(
                    f"{rel} is Layer 6 but has no recorded hash. Run "
                    f"--write-baseline if it was just frozen.")
            elif base[rel] != sha(rel):
                findings["structure"].append(
                    f"{rel} is FROZEN and has changed. Layer 6 records what "
                    f"was true when written; a record that gets edited is no "
                    f"longer evidence. If it is wrong, say so in the document "
                    f"that supersedes it. To re-freeze deliberately: "
                    f"--write-baseline")
        for rel in base:
            if rel not in frozen:
                notes.append(f"{rel} is in the frozen baseline but is no "
                             f"longer Layer 6")
    elif frozen:
        notes.append("no frozen baseline recorded yet — run "
                     f"`{kitconfig.command('check_governance', _CFG)} --write-baseline`")

    # ---------- A1 + A2: references ----------
    checked = 0
    for rel, (layer, _role, _enf) in sorted(governed.items()):
        if layer == 6 or rel in EXEMPT_FILES:
            continue
        seen = set()
        for s in SPAN.findall(read(rel)):
            if s in seen or not looks_like_path(s):
                continue
            seen.add(s)
            checked += 1
            ok, _how = resolve(s, rel, all_tracked)
            if ok:
                continue
            key = "refs" if s.endswith(".md") else "tools"
            findings[key].append(f"{rel} names '{s}', which does not resolve")

    # ---------- A3: single-answer facts ----------
    fact_findings, fact_notes = check_facts(governed)
    findings["facts"] = fact_findings
    notes.extend(fact_notes)

    stats = {"docs": len(docs), "governed": len(governed),
             "frozen": len(frozen), "refs_checked": checked,
             "facts": len(load_facts()[0])}
    return findings, notes, stats


def load_facts():
    """The single-answer registry, parsed from CLAUDE.md's fenced block.

    The block lives in the document rather than in a config file so the two
    cannot drift apart: editing one IS editing the other. That was the reason
    for choosing fenced blocks over docs/governance/*.json in the first place.
    """
    try:
        text = read("CLAUDE.md")
    except Exception:
        return {}, "CLAUDE.md unreadable"
    m = re.search(r"```json governance:facts\s*\n(.*?)\n```", text, re.S)
    if not m:
        return {}, "no governance:facts block in CLAUDE.md"
    try:
        return json.loads(m.group(1)), None
    except json.JSONDecodeError as e:
        return {}, f"governance:facts block is not valid JSON (line {e.lineno})"


FACTS_BLOCK = re.compile(r"```json governance:facts\s*\n.*?\n```", re.S)


def scannable(rel):
    """A document's text with the fact registry removed.

    The registry declares the patterns it forbids " that is what a forbid list
    IS " so the document hosting it contains every one of them. Scanning it
    verbatim flags the registry for declaring itself, which is exactly what
    happened on this increment's first dry run.

    Stripping the block rather than exempting the whole file keeps the host
    document's PROSE under scrutiny, which matters: CLAUDE.md is Layer 1 and the
    most likely place for a contradiction to be written.

    Applied in both directions on purpose. If only the forbid scan stripped it,
    an "assert" phrase could be satisfied by its own declaration in the
    registry while the prose that is supposed to state the rule had quietly
    lost it " a false pass, which is worse than a false alarm.
    """
    return FACTS_BLOCK.sub("", read(rel))


def check_facts(governed):
    """A3 - no two governing documents may disagree on a single-answer fact.

    A1 and A2 ask whether a path exists. This asks whether two documents
    contradict each other, which no path check can see: every path in every one
    of the six false statements the Sep 30 audit found resolved perfectly.

    Both directions are checked. The owner must state the answer, so it cannot
    quietly lose its own rule; and no other Layer 0-5 document may contain a
    forbidden pattern, so a contradiction cannot come back.

    Layer 6 and the spec are exempt for the same reason they are exempt from
    A2: a record of history and a specification of future work must be able to
    name things that are no longer true. The registry itself necessarily
    contains every pattern it forbids.
    """
    facts, err = load_facts()
    if err:
        return [], [err]
    out = []
    for fid, f in sorted(facts.items()):
        owner = f.get("owner")
        if owner not in governed:
            out.append(f"fact '{fid}' names owner '{owner}', which is not a "
                       f"governed document")
            continue
        if f.get("assert") and f["assert"] not in scannable(owner):
            out.append(f"fact '{fid}': its owner {owner} no longer states "
                       f"{f['assert']!r}. The answer must live somewhere.")
        for pat in f.get("forbid", []):
            try:
                rx = re.compile(pat)
            except re.error as e:
                out.append(f"fact '{fid}': forbid pattern {pat!r} is not a "
                           f"valid regex ({e})")
                continue
            for rel, (layer, _role, _enf) in sorted(governed.items()):
                if layer == 6 or rel in EXEMPT_FILES or rel == owner:
                    continue
                if rx.search(scannable(rel)):
                    out.append(
                        f"fact '{fid}': {rel} contains {pat!r}, which "
                        f"contradicts the answer owned by {owner} "
                        f"({f.get('answer', '')!r}). Describe it instead of "
                        f"naming it - a grep cannot tell a note from a claim.")
    return out, []


def write_baseline():
    docs = scan()
    frozen = {r: sha(r) for r, m in docs.items()
              if m and m[0] == 6 and not any(r.startswith(d)
                                             for d in EXEMPT_DIRS)}
    os.makedirs(os.path.dirname(BASELINE), exist_ok=True)
    with open(BASELINE, "w") as fh:
        json.dump({"frozen": frozen}, fh, indent=2, sort_keys=True)
        fh.write("\n")
    print(f"Recorded {len(frozen)} frozen document hash(es) in "
          f"docs/.governance-baseline.json")
    for r in sorted(frozen):
        print(f"  {frozen[r]}  {r}")


def gate_report():
    """(blocking, note) — the shape static_checks.py expects."""
    findings, notes, stats = audit()
    blocking, counts = [], []
    for key, items in findings.items():
        if not items:
            continue
        # Mark which counts will actually fail the build. Saying "report-only"
        # beside a category that blocks is a false statement in the gate's own
        # output, and this gate exists to remove those.
        counts.append(f"{len(items)} {key}"
                      + (" [BLOCKING]" if key in BLOCKING else ""))
        if key in BLOCKING:
            blocking.extend(f"governance/{key}: {i}" for i in items)
    note = None
    if counts:
        any_blocking = any(findings[k] for k in BLOCKING)
        tail = ("failures listed above" if any_blocking
                else "report-only — tools/check_governance.py")
        note = (f"governance: {', '.join(counts)} finding(s) across "
                f"{stats['governed']} governed doc(s) ({tail})")
    elif notes:
        note = f"governance: clean; {notes[0]}"
    return blocking, note


def main():
    if "--write-baseline" in sys.argv:
        write_baseline()
        return 0

    print(f"{_CFG['project.name']} — governing document integrity")
    print("=" * 50)
    findings, notes, stats = audit()

    print(f"\n  {stats['governed']} governed document(s), "
          f"{stats['frozen']} frozen, "
          f"{stats['refs_checked']} reference(s) checked.")

    total = sum(len(v) for v in findings.values())
    titles = {"refs": "A1 " + "—" + " document references",
              "tools": "A2 " + "—" + " tool and config references",
              "facts": "A3 " + "—" + " single-answer facts",
              "structure": "A4 " + "—" + " structural integrity"}
    for key in ("refs", "tools", "facts", "structure"):
        items = findings[key]
        mark = "ok  " if not items else ("FAIL" if key in BLOCKING else "warn")
        print(f"\n  [{mark}] {titles[key]}: {len(items)} finding(s)"
              + ("  [BLOCKING]" if key in BLOCKING else ""))
        for i in items:
            print(f"        - {i}")

    for n in notes:
        print(f"\n  note: {n}")

    if total == 0:
        print("\n  CLEAN — every governed document declares its layer, and "
              "every path it names resolves.")
    else:
        hard = sum(len(findings[k]) for k in BLOCKING)
        print(f"\n  {total} finding(s); {hard} blocking.")
        print("  Report-only categories are warnings. Move a key into "
              "BLOCKING once its count reaches zero.")
    return 1 if any(findings[k] for k in BLOCKING) else 0


if __name__ == "__main__":
    sys.exit(main())
