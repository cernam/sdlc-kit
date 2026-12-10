#!/usr/bin/env python3
"""
Staging-guard check (CH0060), Supabase + Netlify adapter. Read-only: it writes nothing.
sdlc-kit (CH0108): the folders come from sdlc.toml [staging_guards] when the
project has one; with no sdlc.toml (a --root scan) they are the defaults below.

WHY
A written "STAGING ONLY" warning did not stop the paging fixture's user being
created in the production project (EN0043, 30 Oct): the two dashboards look
alike. Since migration 0015 each database carries its own label,
app_settings.environment. Every staging-only script opens with a guard that
raises unless the label is exactly 'staging', and checks the label again
inside every write block, so neither a block run alone nor psql's
ON_ERROR_ROLLBACK gets past it. (One statement selected from inside a block
runs unchecked; each block's comment says so.) This check keeps that true for every script,
including the next one somebody writes.

WHICH FILES
Every *.sql under tests/ and supabase/seeds/, and every *.sql under tools/
whose text says staging only, in any case, with or without a space or hyphen,
or carries the marker (the migrations there do neither; a seeder does). tests/test-results, playwright-report and node_modules are skipped.
No other folder is read: docs/plans/ holds local-run SQL and old drafts.

WHAT EACH MUST HOLD, comments removed (a guard in a comment does not count)
  1. the marker line `-- staging-guard: app_settings.environment`, and the
     guard in code, in one piece: `env` declared from the app_settings read,
     `begin`, then `if env is distinct from 'staging' then raise exception
     'STAGING ONLY` (no default, reassignment or typed-in label between);
  2. no statement that writes outside a DO block;
  3. in every DO block, that guard before the block's first write, and no
     exception handler that could swallow it.
The guard block and the in-block check are in
docs/plans/ticket-CH0060-TEST-2611010748-plan.md, section 3; copy them from
tests/check_staging.sql and tests/seed_worker_users.sql.

WHAT IT DOES NOT PROVE
That a database is labelled correctly (the owner's, by hand: tests/check_staging.sql
on production must refuse); that a guard sits in a branch that runs; or that
a function called from a select writes nothing.

USAGE   python3 tools/check_staging_guards.py [--root <repo>]
EXIT    0 = every staging-only script is guarded, 1 = one or more is not,
        2 = usage error
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "engine"))
import kitconfig  # noqa: E402

DIRS = ("tests", "supabase/seeds")      # the kit's defaults too
CONTENT_DIRS = ("tools",)
try:
    _CFG = kitconfig.load()
    ROOT = _CFG.root
    DIRS = tuple(_CFG["staging_guards.dirs"])
    CONTENT_DIRS = tuple(_CFG["staging_guards.content_dirs"])
except kitconfig.KitConfigError:
    ROOT = Path.cwd()
CONTENT_KEY = re.compile(r"staging[ -]?only", re.I)
SKIP = ("test-results", "playwright-report", "node_modules")
MARKER = "-- staging-guard: app_settings.environment"
GUARD = "is distinct from 'staging'"
# The guard as code, in one piece: env declared from the app_settings read,
# then begin, then the test and a raise exception, with nothing between that
# could change env (a default, a reassignment, a label typed in, a notice).
GUARD_RE = re.compile(r"\benv\s+text\s*:=\s*\(\s*select\s+to_jsonb\(s\)\s*->>\s*'environment'\s+"
                      r"from\s+public\.app_settings\s+s\s+where\s+s\.id\s*=\s*1\s*\)\s*;\s*"
                      r"begin\s+(?P<test>if)\s+env\s+is\s+distinct\s+from\s+'staging'\s+then\s+"
                      r"raise\s+exception\s+'STAGING ONLY")
# An exception handler in a checked block could swallow the refusal.
HANDLER = re.compile(r"(?<!raise)\s+exception\b", re.I)
WRITE = re.compile(r"\b(insert|update|delete|truncate|merge|copy|alter|drop|create|"
                   r"grant|revoke|call|execute|comment)\b", re.I)
DOLLAR = re.compile(r"\$([A-Za-z_][A-Za-z0-9_]*)?\$")


def _blank(s):
    return re.sub(r"[^\n]", " ", s)


def statements(sql):
    """Split SQL into top-level statements. Each is a dict: start (offset),
    line, raw (the text), code (comments blanked), bare (comments and every
    literal's contents blanked; same length as code), bodies (the contents
    of each dollar-quoted string, in order)."""
    out, i, n = [], 0, len(sql)
    start, code, bare, bodies = 0, [], [], []

    def close(end):
        text = "".join(code)
        if text.strip():
            first = start + len(text) - len(text.lstrip())
            out.append({"start": start, "line": sql.count("\n", 0, first) + 1,
                        "raw": sql[start:end], "code": text, "bare": "".join(bare),
                        "bodies": list(bodies)})

    while i < n:
        if sql.startswith("--", i):
            j = sql.find("\n", i)
            j = n if j < 0 else j
            code.append(_blank(sql[i:j]))
            bare.append(_blank(sql[i:j]))
            i = j
            continue
        if sql.startswith("/*", i):
            j = sql.find("*/", i + 2)
            j = n if j < 0 else j + 2
            code.append(_blank(sql[i:j]))
            bare.append(_blank(sql[i:j]))
            i = j
            continue
        c = sql[i]
        if c == '"':
            j = i + 1
            while j < n:
                if sql[j] == '"':
                    if j + 1 < n and sql[j + 1] == '"':
                        j += 2
                        continue
                    break
                j += 1
            j = min(j + 1, n)
            code.append(sql[i:j])
            bare.append('"' + _blank(sql[i + 1:j - 1]) + sql[j - 1:j] if j - i >= 2 else sql[i:j])
            i = j
            continue
        if c in "eE" and sql.startswith("'", i + 1) and not (
                i and (sql[i - 1].isalnum() or sql[i - 1] == "_")):
            j = i + 2
            while j < n:
                if sql[j] == "\\":
                    j += 2
                    continue
                if sql[j] == "'":
                    if j + 1 < n and sql[j + 1] == "'":
                        j += 2
                        continue
                    break
                j += 1
            j = min(j + 1, n)
            code.append(sql[i:j])
            bare.append(sql[i:i + 2] + _blank(sql[i + 2:j - 1]) + sql[j - 1:j])
            i = j
            continue
        if c == "'":
            j = i + 1
            while j < n:
                if sql[j] == "'":
                    if j + 1 < n and sql[j + 1] == "'":
                        j += 2
                        continue
                    break
                j += 1
            j = min(j + 1, n)
            code.append(sql[i:j])
            bare.append("'" + _blank(sql[i + 1:j - 1]) + sql[j - 1:j] if j - i >= 2 else sql[i:j])
            i = j
            continue
        m = DOLLAR.match(sql, i)
        if m and not (i and (sql[i - 1].isalnum() or sql[i - 1] == "_")):
            tag = m.group(0)
            j = sql.find(tag, m.end())
            body_end = n if j < 0 else j
            end = n if j < 0 else j + len(tag)
            bodies.append(sql[m.end():body_end])
            code.append(sql[i:end])
            bare.append(tag + _blank(sql[m.end():body_end]) + sql[body_end:end])
            i = end
            continue
        if c == ";":
            close(i + 1)
            start, code, bare, bodies = i + 1, [], [], []
            i += 1
            continue
        code.append(c)
        bare.append(c)
        i += 1
    close(n)
    return out


def _flat(sql):
    """(code, bare) of a whole text: comments blanked; and literals too."""
    st = statements(sql)
    code = "".join(s["code"] + ";" for s in st)
    bare = "".join(s["bare"] + ";" for s in st)
    return code, bare


def is_do(stmt):
    return re.match(r"\s*do\b", stmt["code"], re.I) is not None


def problems(text):
    """Everything wrong with one script, as short phrases; [] when guarded."""
    out = []
    if MARKER not in text:
        out.append("no marker")
    code, _ = _flat(text)
    if not GUARD_RE.search(code):
        out.append("no guard")
    for s in statements(text):
        if is_do(s):
            if not s["bodies"]:
                out.append(f"a DO block at line {s['line']} with no body")
                continue
            bcode, bbare = _flat(s["bodies"][0])
            g = GUARD_RE.search(bcode)
            w = WRITE.search(bbare)
            if not g or (w and w.start() < g.start("test")):
                out.append(f"a DO block at line {s['line']} without the label check "
                           f"before its first write")
            elif HANDLER.search(bbare):
                out.append(f"a DO block at line {s['line']} with an exception handler, "
                           f"which could swallow the refusal")
        elif WRITE.search(s["bare"]):
            out.append(f"a write outside a checked DO block at line {s['line']}")
    return out


def scanned_files(root=ROOT):
    """Relative paths of every staging-only script under root."""
    root = Path(root)
    found = []
    for dirs, keyed in ((DIRS, False), (CONTENT_DIRS, True)):
        for d in dirs:
            base = root / d
            if not base.is_dir():
                continue
            for p in sorted(base.rglob("*.sql")):
                rel = p.relative_to(root)
                if any(part in SKIP for part in rel.parts):
                    continue
                text = p.read_text(encoding="utf-8", errors="replace")
                if keyed and not (CONTENT_KEY.search(text) or MARKER in text):
                    continue
                found.append(rel.as_posix())
    return found


def unguarded(root=ROOT):
    """(scanned, failing): relative paths of every staging-only script, and of
    each one that is not guarded, with what is wrong."""
    root = Path(root)
    scanned, failing = scanned_files(root), []
    for rel in scanned:
        bad = problems((root / rel).read_text(encoding="utf-8", errors="replace"))
        if bad:
            failing.append(f"{rel} ({'; '.join(bad)})")
    return scanned, failing


def gate_report(root=ROOT):
    """For static_checks.py: (blocking issues, note)."""
    _, failing = unguarded(root)
    return ([f"staging-only SQL without the staging guard: {f}. Copy the guard from "
             f"tests/check_staging.sql and the in-block check from "
             f"tests/seed_worker_users.sql (CH0060)." for f in failing], None)


def main(argv):
    root = ROOT
    if "--root" in argv:
        i = argv.index("--root")
        if i + 1 >= len(argv):
            print("usage: check_staging_guards.py [--root <repo>]")
            return 2
        root = Path(argv[i + 1])
    scanned, failing = unguarded(root)
    for f in failing:
        print(f"  UNGUARDED  {f}")
    if failing:
        print(f"FAIL: {len(failing)} of {len(scanned)} staging-only script(s) "
              f"without the staging guard (CH0060).")
        return 1
    print(f"OK: {len(scanned)} staging-only script(s), each guarded.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
