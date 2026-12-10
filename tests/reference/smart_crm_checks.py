"""
Smart CRM's own static checks, registered in its sdlc.toml (CH0108 D6).

Reference copy: P2 puts this file in smart-crm/tools/ beside
check_design_system.py and sync_backlog.py, which two of these import.
Copied from Smart CRM tools/static_checks.py at 2f6513e; the function bodies
are unchanged. Check 7 (backlog drift) is here, not in the kit, because it
wraps sync_backlog.py, which is Smart CRM's and retires at P2 (D5).
"""
import os
import re
import sys

# sdlc-kit (CH0108 D6): the runner in plugin/engine/static_checks.py binds
# these before calling a check, so each check's body is Smart CRM's, unchanged:
# issues and warnings are the runner's own lists, ROOT the project, APP its
# source file (sdlc.toml [checks] source_file).
issues = []
warnings = []
ROOT = ""
APP = ""


def check_unguarded_status_lookups(src):
    """Find STATUSES[x.status] or TIERS[x.tier] NOT followed by a fallback (|| or ?)."""
    # Match STATUSES[ something .status ] . property  — without a nearby || fallback
    pattern = re.compile(r"(STATUSES|TIERS)\[([a-zA-Z_]+)\.(status|tier)\]\.")
    for m in pattern.finditer(src):
        # Look at the ~40 chars before to see if it's guarded with || or a ternary check
        start = max(0, m.start() - 60)
        context = src[start:m.end() + 20]
        if "||" not in context and "?" not in context and "STATUSES[" + m.group(2) not in context.replace(m.group(0), ""):
            line_no = src[:m.start()].count("\n") + 1
            issues.append(f"Line ~{line_no}: unguarded {m.group(1)}[{m.group(2)}.{m.group(3)}] "
                          f"lookup — crashes if value is unknown. Add '|| {m.group(1)}.new' fallback.")


def check_unpacked_entity_nouns(src):
    """
    The entity noun ("account") must come from PACKS, not from a literal.

    P1a moved 37 sites into the pack. This is what stops the 38th being
    written inline — the same protection the STATUSES rule gives status
    labels, except this one runs.

    Two legitimate escapes, both explicit:
      // pack-exempt: login  — the user's SIGN-IN account, not a CRM record.
                               A dental org's login is still an account.
      // pack-exempt: P2     — status/tier definitions and AI prompt framing,
                               deferred. Remove the marker when P2 ships and
                               this check will insist they are packed.

    Conservative by design. A check that cries wolf gets ignored, so bare
    lowercase identifiers ('accounts' the table) are not labels and are
    skipped.
    """
    lines = src.split("\n")
    try:
        lo = src[: src.index("const PACKS = {")].count("\n") + 1
        hi = src[: src.index("const PACK = PACKS.pharma;")].count("\n") + 1
    except ValueError:
        issues.append("PACKS constant not found — the industry pack is missing "
                      "from src/app.jsx. See CLAUDE.md.")
        return

    entity = re.compile(r"\baccounts?\b", re.I)
    strings = re.compile(r"'([^'\n]{2,200})'|\"([^\"\n]{2,200})\"|>([^<>{}\n]{2,200})<")
    codey = re.compile(r"smart_crm|className=|\.eq\(|\.from\(|select\(|order\(|"
                       r"user_id|is_ortho|pinLat|localStorage|supabase|deleted_at|"
                       r"/accounts|import |require\(")

    for n, line in enumerate(lines, 1):
        if lo <= n <= hi:
            continue                      # the pack itself
        if "pack-exempt" in line:
            continue
        if n > 1 and "pack-exempt" in lines[n - 2]:
            continue                      # marker on the line above
        stripped = line.strip()
        if stripped.startswith("//") or stripped.startswith("*"):
            continue
        if codey.search(line):
            continue
        for m in strings.finditer(line):
            v = (m.group(1) or m.group(2) or m.group(3) or "").strip()
            if not v or v.startswith("http"):
                continue
            if " " not in v and v[:1].islower():
                continue                  # an identifier, not a label
            if entity.search(v):
                issues.append(
                    f"Line {n}: hardcoded entity noun in a user-facing string — "
                    f"{v[:60]!r}. Read it from the pack (pack.entity / pack.copy), "
                    f"or mark it '// pack-exempt: <why>' if it genuinely is not "
                    f"industry vocabulary."
                )
                break


def check_design_system(_src):
    """DESIGN-SYSTEM.md conformance, via tools/check_design_system.py.

    Mostly report-only on purpose: enforcing the type scale today would fail
    a file that still has 23 font sizes, and every build would break until
    the token increment lands. Three things do block — an identity violation,
    a category the design checker lists as BLOCKING, and any count that rose
    above its baseline (new debt).

    Degrades to a warning if the design checker is missing or throws. A
    design check must never be the reason a build cannot run.
    """
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import check_design_system as ds
        blocking, note = ds.gate_report()
    except Exception as e:
        warnings.append(f"design-system check skipped ({type(e).__name__}: {e}). "
                        f"See tools/check_design_system.py.")
        return
    for b in blocking:
        issues.append(b)
    if note:
        warnings.append(note)


def check_backlog_drift(_src):
    """docs/BACKLOG.md against the tickets actually shipped on main.

    DEPLOY_CHECKLIST step 9 requires a Shipped row whenever a ticket ships.
    tools/sync_backlog.py has always been able to detect a missing one, but
    nothing ran it — so the step was skipped for three consecutive promotes
    on Sep 29 and the drift was found by reading the checklist rather than by
    any tool. This runs it.

    WARNING ONLY, never blocking. A missing table row is a record-keeping
    lapse, not a broken build. Failing a deploy over a markdown table is how
    you train someone to bypass the gate.

    Degrades to a warning if sync_backlog.py is missing or throws.
    """
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import sync_backlog as sb
        missing, unknown, _ = sb.drift_report()
    except Exception as e:
        warnings.append(f"backlog drift check skipped ({type(e).__name__}: {e}). "
                        f"See tools/sync_backlog.py.")
        return

    bits = []
    if missing:
        bits.append(f"{len(missing)} shipped ticket(s) missing from the Shipped "
                    f"table ({', '.join(sorted(missing))})")
    if unknown:
        bits.append(f"{len(unknown)} table hash(es) not on main "
                    f"({', '.join(sorted(unknown))})")
    if bits:
        warnings.append(
            "backlog: " + "; ".join(bits) +
            " — DEPLOY_CHECKLIST step 9. Run: python3 tools/sync_backlog.py")


CHECKS = {
    "status-lookups": check_unguarded_status_lookups,   # check 3
    "entity-nouns": check_unpacked_entity_nouns,        # check 2
    "design-system": check_design_system,               # check 6
    "backlog-drift": check_backlog_drift,               # check 7
}
