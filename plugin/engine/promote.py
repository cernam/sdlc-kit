#!/usr/bin/env python3
"""
promote.py - walk DEPLOY_CHECKLIST.md steps 6 and 10-20, one at a time.

Each step prints its number, its title and the exact command, then waits for
Enter. A step that fails stops the run, names itself, shows the command's own
output and says what to do. Nothing after a failed step runs. Every step is
idempotent, so after fixing the problem you run promote.py again: the steps
that already happened are detected from the repo and skipped.

Commands run as argument lists. There is no shell between this file and git,
so a quote, a flag or a multi-line message cannot be parsed into something
other than what was meant. The commit message is one line; the files are
staged by path, never with -A.

This is a human's tool. It refuses to run without a terminal, and Claude Code
is denied it in .claude/settings.json, because a script that runs git is
exactly what the permission rules cannot see through.

Added Oct 5 2026 after a failed `git commit -m` was followed, step by step,
by a merge and a production deploy of an uncommitted tree.

PR5 (23 Oct): an apply script may leave .claude/handoff.json with the step-11
files and message and the step 10 findings it expected. promote.py uses it while
it is still true of the tree; `python3 promote.py --no-handoff` ignores it.

sdlc-kit (CH0108): every project value the P0 inventory quoted comes from
sdlc.toml; a few generic literals (PENDING, docs/.design-baseline.json in a
step title, the tools/clean_backups fix-it text) stay as written. The step numbers
it prints come from [promote] steps (was SHOWN); commands such as the deploy
come from [deploy], and a command starting with python3 runs on this
interpreter, as the original's [PY, ...] lists did.
"""
import hashlib
import importlib.util
import json
import os
import re
import shlex
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import kitconfig  # noqa: E402

try:
    CFG = kitconfig.load()
except kitconfig.KitConfigError as e:
    sys.exit(f"promote.py: {e}")
ROOT = str(CFG.root)


def kit_cmd(name):
    """A kit command as the project types it (sdlc-kit #21)."""
    return kitconfig.command(name, CFG)


BACKLOG = CFG["backlog.file"]
BACKLOG_TOOL = CFG["backlog.tool"]
TESTS = CFG["tests.dir"]
APP = CFG["version.file"]
VERSION_FILES = [APP, *CFG["version.also_in"]]
PREFIX = CFG["version.prefix"]
SRC_DIRS = [d.rstrip("/") + "/" for d in CFG["deploy.fingerprint_dirs"]]
SRC = " or ".join(SRC_DIRS)                     # "src/" for the first project
WORKSPACE = CFG["project.workspace"]
DESIGN_BASELINE = CFG["report.design_baseline"]
PY = sys.executable
TICKET = re.compile(r"^([A-Z]{1,3}\d[A-Za-z0-9-]*)\b")
ANSI = re.compile(r"\x1b\[[0-9;]*m")
# CH0105-DOC-2612081858: DEPLOY_CHECKLIST.md numbers its steps 1 to 22. The
# names below (5, "9b", 10 ... 17) are the call sites' own and stay with the
# functions step5() to step17() until sdlc-kit P1 moves the step list into
# config; every number printed goes through shown(). tools/static_checks.py
# check 10 reads this table, and tools/test_promote.py case 57 checks that
# every name a call passes is in it.
SHOWN = {st["name"]: st["shown"] for st in CFG["promote.steps"]}   # sdlc.toml [promote] steps


def shown(n):
    try:
        return SHOWN[str(n)]
    except KeyError:
        sys.exit(f"promote.py: step {n!r} is not in sdlc.toml [promote] steps")


def cmd(key):
    """A command from sdlc.toml, as an argument list; a leading python3 runs on
    this interpreter (the original ran [PY, ...]). Empty: stop, naming the key."""
    text = CFG[key]
    if not text:
        sys.exit(f"promote.py: sdlc.toml has no {key}; this step needs it")
    parts = shlex.split(text)
    return [PY, *parts[1:]] if parts[0] == "python3" else parts


# ----------------------------------------------------------------- helpers
def git(*args, check=False):
    r = subprocess.run(["git", "--no-optional-locks", *args], cwd=ROOT,
                       capture_output=True, text=True)
    if check and r.returncode != 0:
        raise RuntimeError(r.stderr.strip() or r.stdout.strip())
    return r.stdout.strip()


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


def show(cmd):
    print("    $ " + " ".join(cmd))


def run(cmd, capture=False):
    """Run a command list in the repo. Returns (returncode, output)."""
    show(cmd)
    if capture:
        r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
        out = (r.stdout or "") + (r.stderr or "")
        print(out.rstrip())
        return r.returncode, out
    r = subprocess.run(cmd, cwd=ROOT)
    return r.returncode, ""


def ask(prompt):
    try:
        return input(prompt).strip()
    except EOFError:
        stop("input ended; nothing more was run.")


def pause(n, title):
    a = ask(f"\n  [Enter] run step {shown(n)}, q to stop: ")
    if a.lower() == "q":
        stop(f"stopped before step {shown(n)} at your request.")


def yes(prompt):
    while True:
        a = ask(prompt + " [y/n]: ").lower()
        if a in ("y", "yes"):
            return True
        if a in ("n", "no"):
            return False


def head(n, title):
    print(f"\n{'=' * 70}\n  Step {shown(n)}. {title}\n{'=' * 70}")


def done(n, why):
    print(f"\n  Step {shown(n)}: already done ({why}). Skipped.")


def stop(msg, n=None):
    where = f" at step {shown(n)}" if n else ""
    print(f"\n{'!' * 70}\n  STOPPED{where}: {msg}")
    print(f"  Nothing after this ran. Fix it, then run `{kit_cmd('promote')}`")
    print(f"  again; completed steps are detected and skipped.\n{'!' * 70}")
    sys.exit(1)


# ------------------------------------------------------------------- state
def branch():
    return git("rev-parse", "--abbrev-ref", "HEAD")


def porcelain():
    """git status lines, untouched: a leading space is part of the format."""
    r = subprocess.run(["git", "--no-optional-locks", "status", "--porcelain",
                        "--untracked-files=no"], cwd=ROOT,
                       capture_output=True, text=True)
    return [l for l in r.stdout.splitlines() if l.strip()]


def dirty_tracked():
    return [l[3:] for l in porcelain()]


def untracked():
    """New files git does not know yet, such as a ticket plan. Stageable."""
    r = subprocess.run(["git", "--no-optional-locks", "status", "--porcelain",
                        "--untracked-files=all"], cwd=ROOT,
                       capture_output=True, text=True)
    return [l[3:] for l in r.stdout.splitlines() if l.startswith("??")]


def version_in(text):
    m = re.search(re.escape(PREFIX) + r"(\d+\.\d+\.\d+)", text)
    return m.group(1) if m else None


def backlog_text(n=None):
    """CH0121-TOOL-2612131614 (sdlc-kit #20, D2): the backlog file's text, or
    None when the project has no backlog: no file and no [backlog] tool set, as
    after the move to GitHub Issues. A backlog that is configured (the tool set)
    but whose file is missing is an accident, so step n stops naming it rather
    than skipping it quietly."""
    if BACKLOG and os.path.isfile(os.path.join(ROOT, BACKLOG)):
        return read(BACKLOG)
    if BACKLOG_TOOL:
        stop(f"{BACKLOG} is missing but sdlc.toml sets [backlog] tool {BACKLOG_TOOL}; "
             "restore the file, or remove the [backlog] settings once the backlog "
             "has moved.", n)
    return None


def production_hash():
    """The commit the backlog file says production was deployed from; None
    when it names none or the project has no backlog (backlog_text). Its
    callers check backlog_text with their step first, so a configured file
    that is missing has already stopped there."""
    text = backlog_text()
    m = re.search(r"production at `([0-9a-f]{7,})`", text[:400]) if text is not None else None
    return m.group(1) if m else None


def same(a, b):
    return git("rev-parse", a) == git("rev-parse", b)


def last_e2e():
    p = os.path.join(ROOT, TESTS, "test-results", "results.json")
    if not os.path.exists(p):
        return None
    try:
        with open(p, encoding="utf-8") as f:
            r = json.load(f)
        return {"url": r.get("config", {}).get("metadata", {}).get("baseURL"),
                **{k: r.get("stats", {}).get(k) for k in
                   ("expected", "unexpected", "flaky", "skipped")}}
    except (ValueError, OSError):
        return None


RUN_RECORD = os.path.join(TESTS, "test-results", "run_tests.json")


def full_suite_problem():
    """CH0090-TOOL-2611181905, CH0094-TOOL-2611191029. None when results.json is the full
    staging suite as run_tests.py ran it, on the latest draft build.py
    deployed, with src/ unchanged since that draft was built; else why not,
    ending with the command that fixes it. Playwright empties
    tests/test-results/ at the start of every run, so a later direct
    `npx playwright test <spec>` takes run_tests.py's record away; build.py
    --deploy-draft writes .last_draft.json before the suite runs."""
    url = (last_e2e() or {}).get("url")
    redeploy = f"`cd {WORKSPACE} && {CFG['deploy.draft_cmd']}`"
    again = (f"`cd {WORKSPACE} && {CFG['tests.run_cmd']} {url}`" if url
             else redeploy)
    try:
        with open(os.path.join(ROOT, RUN_RECORD), encoding="utf-8") as f:
            m = json.load(f)
    except (OSError, ValueError):
        return (f"run_tests.py did not make it (no {RUN_RECORD}): "
                f"a direct npx playwright run, which can be a single spec. Run {again}")
    if m.get("target") != "staging" or m.get("suite") != "full":
        return (f"it was the {m.get('target')} {m.get('suite')} run, not the full staging "
                f"suite. Run {again}")
    try:
        with open(os.path.join(ROOT, TESTS, "test-results", "results.json"), "rb") as f:
            sha = hashlib.sha256(f.read()).hexdigest()
    except OSError:
        return f"results.json cannot be read. Run {again}"
    if m.get("results_sha256") != sha:
        return f"results.json changed after run_tests.py recorded the run. Run {again}"
    try:
        with open(os.path.join(ROOT, LAST_DRAFT), encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return f"there is no draft record ({LAST_DRAFT}). Run {redeploy}"
    if (m.get("base_url") or "").rstrip("/") != (d.get("url") or "").rstrip("/"):
        return (f"the full run was on {m.get('base_url')}, but the latest draft is "
                f"{d.get('url')}. Run `cd {WORKSPACE} && {CFG['tests.run_cmd']} "
                f"{d.get('url')}`")
    if d.get("src_fingerprint") != src_fingerprint():
        return f"{SRC} changed since the latest draft was built. Run {redeploy}"
    return None


LAST_DRAFT = ".last_draft.json"


def src_fingerprint():
    """CH0094-TOOL-2611191029: the kit's src_fingerprint.py (plugin/engine), the same code build.py records with the draft."""
    spec = importlib.util.spec_from_file_location(
        "src_fingerprint", os.path.join(HERE, "src_fingerprint.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.fingerprint(ROOT)


# ------------------------------------------------------------------- steps
def src_changed():
    """True when src/ differs from HEAD, or a new file sits under src/
    untracked."""
    changed = [l for l in git("diff", "HEAD", "--", *SRC_DIRS).splitlines()
               if l[:1] in "+-" and not l.startswith(("+++", "---"))]
    if changed:
        return True
    return any(f.startswith(tuple(SRC_DIRS)) for f in untracked())


def leftover():
    """PR4. What git status shows: tracked changes and untracked files that
    are not ignored."""
    r = subprocess.run(["git", "--no-optional-locks", "status", "--porcelain",
                        "--untracked-files=all"], cwd=ROOT,
                       capture_output=True, text=True)
    return [l for l in r.stdout.splitlines() if l.strip()]


HANDOFF = ".claude/handoff.json"
HANDOFF_USED = ".claude/handoff.last.json"
# CH0003: findings step 10 never passes on a handoff file's word: Claude Code's
# permissions (pre_promote.py section 13). It prints their lines and asks
# the owner to confirm they reviewed them. promote.py decides this by section
# number; tools/test_promote.py keeps it equal to the template's REVIEW.
REVIEW = ("13",)
# CH0005: a late read receipt joins the same question when the receipt holds
# its written reason (pre_promote.py section 10 gives it as the finding's item).
# A LATE with no reason stays an ordinary finding; a receipt FAIL still stops.
LATE_MSG = "receipt LATE for "
# CH0006: Inbox rows untriaged past the Monday review (pre_promote.py section
# 14) are a notice: listed at step 10 on every promote, never a stop, with or
# without a handoff. tools/test_promote.py keeps it equal to the template's.
NOTICE = ("14",)


def finding_keys(out):
    """PR5. Keys of the FLAGs in a `pre_promote.py --json` report: one per
    item, else section|msg. None when the report has no FINDINGS_JSON line."""
    line = next((l for l in out.splitlines() if l.startswith("FINDINGS_JSON ")), None)
    if line is None:
        return None
    keys = []
    for f in json.loads(line[len("FINDINGS_JSON "):]):
        keys += ([f"{f['section']}|{i}" for i in f["items"]]
                 or [f"{f['section']}|{f['msg']}"])
    return keys


def late_reasons(out):
    """CH0005. {key: (ticket, reason)} for each section-10 LATE finding in a
    `pre_promote.py --json` report that carries the receipt's written reason."""
    line = next((l for l in out.splitlines() if l.startswith("FINDINGS_JSON ")), None)
    found = {}
    for f in json.loads(line[len("FINDINGS_JSON "):]) if line else []:
        if f["section"] != "10" or not f["msg"].startswith(LATE_MSG):
            continue
        ticket = f["msg"][len(LATE_MSG):].partition(":")[0]
        for i in f["items"]:
            reason = i[len("reason: "):].strip() if i.startswith("reason: ") else ""
            if reason:
                found[f"10|{i}"] = (ticket, reason)
    return found


# The template's sha256() hashes the same raw bytes and gives None for a
# missing file too; tools/test_promote.py case 40 keeps them equal.
def sha256_of(rel):
    p = os.path.join(ROOT, rel)
    if not os.path.isfile(p):
        return None
    with open(p, "rb") as f:
        data = f.read()
    return hashlib.sha256(data).hexdigest()


def load_handoff():
    """PR5. (handoff, None) while .claude/handoff.json is still true of the
    tree, else (None, why) and promote.py asks as it always did. The file
    saves typing and is never a gate: step 10 still prints every FLAG and step 11
    still shows the files and message before the commit."""
    if "--no-handoff" in sys.argv:
        return None, "--no-handoff given"
    p = os.path.join(ROOT, HANDOFF)
    if not os.path.exists(p):
        return None, "no handoff file"
    try:
        with open(p, encoding="utf-8") as f:
            h = json.load(f)
        at, files, msg, exp = h["head"], h["files"], h["message"], h["expected"]
    except (ValueError, KeyError, TypeError, OSError):
        return None, "the handoff file cannot be read"
    if not isinstance(files, dict) or not isinstance(exp, list) or not msg:
        return None, "the handoff file is incomplete"
    if git("rev-parse", "HEAD") != at:
        return None, "HEAD has moved since the apply script wrote it"
    for rel, sha in files.items():
        if sha256_of(rel) != sha:
            return None, f"{rel} changed since the apply script wrote it"
    present = set(dirty_tracked()) | set(untracked())
    extra = sorted(f for f in present if f not in files)
    if extra:
        return None, f"also changed, not in the handoff: {', '.join(extra)}"
    idle = sorted(f for f in files if f not in present)
    if idle:
        return None, f"in the handoff with nothing to commit: {', '.join(idle)}"
    return h, None


def step5():
    head(5, "Manual click-through on the staging draft (not coverable by a tool)")
    if not src_changed():
        return done(5, f"nothing under {SRC} changed; nothing to click through")
    e = last_e2e()
    if e is None:
        stop(f"no {TESTS}/test-results/results.json; run `{CFG['deploy.draft_cmd']}` "
             "first (step 5).", 5)
    print(f"  Last E2E run: {e['expected']} passed, {e['unexpected']} failed, "
          f"{e['skipped']} skipped, against {e['url']}")
    why = full_suite_problem()
    if why:
        stop(f"the last E2E run is not the full staging suite of this code: {why}.", 5)
    if e["unexpected"]:
        stop("the last E2E run had failures. Fix on dev and redeploy the "
             "draft.", 5)
    if not yes("  Did you open that draft and click through the changed "
               "screens, desktop and phone?"):
        stop("do the click-through, then run promote.py again.", 5)


def step9b():
    """AC2 (ai-coach, 14 Oct). The state report used to run only at step 20,
    after the push, so a FLAG it raised (a stale design baseline, prose in a
    machine-read backlog column, a transient file) surfaced one promote too
    late. Run it here, while the change is still uncommitted on dev, so the
    fix lands in the same commit."""
    head("9b", "State report before the commit (pre_promote.py --quiet)")
    if branch() != "dev" or not dirty_tracked():
        return done("9b", "nothing uncommitted on dev")
    pause("9b", "")
    cmd = [PY, os.path.join(HERE, "pre_promote.py"), "--quiet", "--json"]
    show(cmd)
    r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    out = (r.stdout or "") + (r.stderr or "")
    print("\n".join(l for l in out.rstrip().splitlines()
                    if not l.startswith("FINDINGS_JSON ")))
    flags = [l.strip() for l in out.splitlines() if l.strip().startswith("FLAG")]
    # RR2 (17 Oct): a receipt FAIL is a changed file the receipt does not name,
    # or a quoted line that is not in the file. That is not a judgement call;
    # stop. LATE stays a question below, like every other FLAG.
    hard = [f for f in flags if f.startswith("FLAG  receipt FAIL")]
    if hard:
        print(f"\n  {hard[0]}")
        stop("the read receipt fails. Fix .receipts/<ticket>.md (or the code it "
             f"misquotes), run `{kit_cmd('check_receipt')} <ticket>`, then "
             f"`{kit_cmd('promote')}` again.", "9b")
    # PR5: with a handoff file still true of the tree, a FLAG the apply script
    # expected passes without a question and any other FLAG stops.
    # CH0003: a FLAG in a REVIEW section is never passed on the handoff's word;
    # its lines are printed, the owner confirms them, and step 11 records it.
    # CH0005: so is a late receipt with its written reason.
    keys = finding_keys(out)
    if keys is None:
        stop("pre_promote.py printed no FINDINGS_JSON line.", "9b")
    late = late_reasons(out)
    review = [k for k in keys if k.partition("|")[0] in REVIEW or k in late]
    notice = [k for k in keys if k.partition("|")[0] in NOTICE]
    keys = [k for k in keys if k not in notice]
    if notice:
        print("\n  Notice, not a stop: Inbox rows untriaged past the Monday review "
              "(section 14):")
        print("\n".join("    " + k.partition("|")[2] for k in notice))
    h, why = load_handoff()
    if h is not None:
        unexpected = [k for k in keys if k not in h["expected"] and k not in review]
        print(f"\n  Handoff file from {h.get('script', 'the apply script')}:")
        for k in keys:
            mark = ("UNEXPECTED  " if k in unexpected
                    else "REVIEW      " if k in review else "expected    ")
            print("    " + mark + k[:150])
        if unexpected:
            stop(f"{len(unexpected)} finding(s) the apply script did not expect, "
                 "marked UNEXPECTED above. Fix them on dev, or run "
                 f"`{kit_cmd('promote')} --no-handoff` to judge them yourself.", "9b")
        if review:
            return review_question(review, late)
        print(f"  {len(keys)} finding(s), all expected; no question."
              if keys else "  No findings.")
        return []
    print(f"\n  No handoff in use ({why}).")
    approved = review_question(review, late) if review else []
    others = [k for k in keys if k not in review]
    if others:
        print(f"\n  {len(others)} other finding(s) above. Fix them on dev now and they ride in this commit.")
        if not yes("  Continue to the commit anyway?"):
            stop(f"fix the flagged items, then run `{kit_cmd('promote')}` again.", "9b")
    elif not review:
        print("  No findings.")
    return approved


def review_question(review, late=None):
    """CH0003, CH0005. What step 10 never passes on a handoff's word, directly
    above one question: the changed permission lines, and a late receipt's
    written reason. y returns the step-11 commit body lines; n stops, and
    nothing is committed or recorded."""
    late = late or {}
    perms = [k.partition("|")[2] for k in review if k not in late]
    body = []
    if perms:
        print("\n  Permission change for your review (tests/RUBRICS.md surface 6):")
        print("\n".join("    " + l for l in perms))
        body.append("Permission change reviewed at step 10: " + "; ".join(perms))
    for k in review:
        if k in late:
            ticket, reason = late[k]
            print(f"\n  Late read receipt ({ticket}), the reason written in it:")
            print("    " + reason)
            body.append(f"Late read receipt accepted at step 10 ({ticket}): {reason}")
    if not yes("  Reviewed? continue"):
        stop("not reviewed. Nothing was committed; run promote.py again when "
             "you have.", "9b")
    print("  Reviewed; the step-11 commit body will record it.")
    return body


def step10(reviewed=()):
    head(10, "Commit, by path, one-line message")
    dirty = dirty_tracked()
    new = untracked()
    # PR4: on dev, an untracked file that is not ignored is work too, so a
    # rerun after the post-commit stop below offers the file left out.
    if not dirty and not (new and branch() == "dev"):
        return done(10, "nothing to commit")
    rc, _ = run([PY, BACKLOG_TOOL], capture=True) if BACKLOG_TOOL else (0, "")
    print("\n  git status --short:")
    print("\n".join("    " + l for l in porcelain()))
    if new:
        print("\n".join("    ?? " + f for f in new))
    # PR5: the apply script's answers, shown for one Enter.
    files = msg = None
    h, why = load_handoff()
    if h is not None:
        print(f"\n  From the handoff file ({h.get('script', 'the apply script')}):")
        print("    files:   " + " ".join(sorted(h["files"])))
        print("    message: " + h["message"])
        if ask("  Enter commits these; n types them yourself: ").lower() in ("", "y", "yes"):
            files, msg = sorted(h["files"]), h["message"]
        else:
            h = None
    else:
        print(f"\n  No handoff in use ({why}).")
    if files is None:
        files = ask("\n  Files to stage, space-separated (never -A or .; an empty answer stops the run): ").split()
    if not files or any(f in ("-A", ".", "--all") for f in files):
        stop("stage by path. Type the file paths from the list above.", 10)
    unknown = [f for f in files if f not in dirty and f not in new]
    if unknown:
        stop(f"not in the list above: {' '.join(unknown)}", 10)
    if any(f.startswith(tuple(SRC_DIRS)) for f in files):
        here = version_in(read(APP))
        there = version_in(git("show", f"main:{APP}"))
        if here == there:
            stop(f"{SRC} is in this commit but the version is still {here}, "
                 "the same as main. README.md: bump it on dev as part of the "
                 f"change (grep -n \"{PREFIX}\" {' '.join(VERSION_FILES)}).", 10)
    if msg is None:
        msg = ask("  Commit message, one line: ")
    if not msg or "\n" in msg or len(msg) < 12:
        stop("the message must be one non-empty line.", 10)
    m = TICKET.match(msg)
    text = backlog_text(10) if m else None
    if m and text is None:
        print(f"  No {BACKLOG}; Shipped-row check skipped.")
    elif m and f"| {m.group(1)} |" not in text:
        stop(f"message names ticket {m.group(1)} but {BACKLOG} has no "
             f"Shipped row for it (step 9). Add the row and include "
             f"{BACKLOG} in the files.", 10)
    if h is None:
        pause(10, "")
    rc, _ = run(["git", "add", "--", *files])
    if rc:
        stop("git add failed.", 10)
    cmd = ["git", "commit", "-m", msg]
    if reviewed:
        # CH0003, CH0005: each step 10 approval is a paragraph of the body, worded
        # by review_question(); the subject stays one line.
        for line in reviewed:
            cmd += ["-m", line]
    rc, _ = run(cmd)
    if rc:
        stop("git commit failed (its output is above).", 10)
    # CH0003: retired after any commit, used or not, so a handoff the promote
    # did not use cannot block the next apply script.
    if os.path.exists(os.path.join(ROOT, HANDOFF)):
        os.replace(os.path.join(ROOT, HANDOFF), os.path.join(ROOT, HANDOFF_USED))
        print(f"  Handoff {'used' if h is not None else 'not used'}; "
              f"kept as {HANDOFF_USED}.")
    # PR4: nothing may be left behind. A file left
    # out of the commit never reaches main, and nothing else would say so.
    left = leftover()
    if left:
        print("\n  git status after the commit:")
        print("\n".join("    " + l for l in left))
        stop("the commit left the files above out. Commit them too (a second "
             "commit is fine) or add them to .gitignore, then run promote.py "
             "again.", 10)
    print("  OK: nothing left out of the commit.")


def step11():
    head(11, "Merge dev into main (fast-forward only)")
    if same("main", "dev"):
        if branch() != "main":
            pause(11, "")
            rc, _ = run(["git", "checkout", "main"])
            if rc:
                stop("could not check out main.", 11)
        return done(11, "main already at dev")
    pause(11, "")
    rc, _ = run(["git", "checkout", "main"])
    if rc:
        stop("could not check out main. A modified file is in the way; "
             "step 11 should have committed it.", 11)
    rc, _ = run(["git", "merge", "--ff-only", "dev"])
    if rc:
        stop("main did not fast-forward to dev. Do not force it; look at "
             "`git log main..dev` and `git log dev..main`.", 11)


def health(n):
    rc, out = run(cmd("deploy.health_cmd"), capture=True)
    plain = ANSI.sub("", out)
    # A verdict line starts with FAIL. The footer "Review any WARN/FAIL lines
    # above" does not, and matched a bare substring on the first real run.
    if re.search(r"^\s*FAIL\b", plain, re.M):
        stop("health_check.py reported FAIL (lines above). If it is only the "
             "HTTP checks, the network may be down; otherwise do not deploy.", n)
    return plain


def deploy_decision():
    """PR4. ("deploy" | "skip", reason), or (None, reason) when the repo cannot
    tell: the backlog header names no production commit, or one git does not
    have, or the project has no backlog file (CH0121, D2). An unreadable range
    must not read as "no src/ change"."""
    if backlog_text(12) is None:
        return None, f"no {BACKLOG} names the production commit"
    prod = production_hash()
    if not prod:
        return None, f"line 4 of {BACKLOG} names no production commit"
    if not git("rev-parse", "--verify", "-q", f"{prod}^{{commit}}"):
        return None, f"{BACKLOG} names production at {prod}, which is not a commit here"
    changed = git("log", "--oneline", f"{prod}..main", "--", *SRC_DIRS)
    if changed:
        return "deploy", (f"{SRC} changed on main since production at {prod}:\n"
                          + "\n".join("      " + l for l in changed.splitlines()))
    return "skip", f"no {SRC} change on main since production at {prod}"


def step12():
    head(12, "Health check, then deploy (build.py writes production, CH0087-OPS-2611180920)")
    if branch() != "main":
        stop("not on main; step 12 did not complete.", 12)
    decision, why = deploy_decision()
    if decision is None:
        print(f"  The repo cannot tell whether to deploy: {why}.")
        decision = "deploy" if yes("  Deploy to production?") else "skip"
    else:
        print(f"  Decision: {decision}. {why}")
    if decision == "skip":
        print(f"  Nothing new would reach {CFG['deploy.production_url']}: no deploy, no health check.")
        return "skipped"
    pause(12, "")
    health(12)
    print("\n  build.py --deploy has its own tree gate and static checks.")
    rc, _ = run(cmd("deploy.prod_cmd"))
    if rc:
        stop("the deploy was refused or failed (output above).", 12)
    return "deployed"


MIGRATIONS = CFG["migrations.dir"]
PENDING = "docs/.migrations-pending.json"


def migrations_in_promote():
    """PR4. Files under the migrations folder (sdlc.toml [migrations] dir) added or changed between
    origin/main and main: what this promote carries. None when origin/main is
    missing, because then the repo cannot tell."""
    if not git("rev-parse", "--verify", "-q", "origin/main"):
        return None
    out = git("diff", "--name-only", "--diff-filter=AM", "origin/main", "main",
              "--", MIGRATIONS + "/")
    return [l for l in out.splitlines() if l]


def newest_migration():
    d = os.path.join(ROOT, MIGRATIONS)
    sql = sorted(f for f in os.listdir(d) if f.endswith(".sql")) if os.path.isdir(d) else []
    return sql[-1] if sql else "none"


def read_pending():
    p = os.path.join(ROOT, PENDING)
    if not os.path.exists(p):
        return []
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def write_pending(items):
    p = os.path.join(ROOT, PENDING)
    if items:
        os.makedirs(os.path.dirname(p), exist_ok=True)   # CH0121: no docs/ without a backlog
        with open(p, "w", encoding="utf-8") as f:
            json.dump(items, f, indent=2)
            f.write("\n")
    elif os.path.exists(p):
        os.remove(p)


def choose(prompt, options):
    while True:
        a = ask(f"{prompt} [{'/'.join(options)}]: ").lower()
        if a in options:
            return a


def step13(deployed):
    """PR4. The repo cannot see the production database, so this asks when a
    migration is in play: a file under the migrations folder in this promote,
    or one recorded earlier as written-runs-later. Otherwise it says so and
    asks nothing. Returns the pending list; step 17 writes and commits it, so
    a run that stops before step 17 leaves no half-recorded state."""
    head(13, "Migration on production, only if this change touches the DB")
    before = read_pending()
    pending = list(before)
    files = migrations_in_promote()
    if files is None:
        print("  origin/main is missing, so the repo cannot tell which commits "
              "this promote carries.")
        if yes(f"  Does this change include a migration ({MIGRATIONS})?"):
            print(f"  Run the same reviewed SQL in {CFG['migrations.run_where']} "
                  "and confirm the verification SELECTs.")
            if not yes("  Done, verified against real data?"):
                stop("run the migration, then run promote.py again.", 13)
        files = []
    elif not files and not before:
        print(f"  Decision: nothing to run. No file under {MIGRATIONS}/ changed "
              f"in origin/main..main; the newest migration is "
              f"{newest_migration()}.")
        return pending
    if files:
        print("  Migration files in this promote:")
        print("\n".join("    " + f for f in files))
        print("    r  run on production now, verification SELECTs confirmed")
        if deployed == "deployed":
            options = ["r", "s"]
            print(f"       (later is not offered: this promote deploys {SRC}, and "
                  "the migration runs right after the code)")
        else:
            options = ["r", "l", "s"]
            print(f"    l  written now, runs later: recorded in {PENDING},")
            print("       FLAGged by pre_promote.py and asked about here until confirmed")
        print("    s  stop")
        a = choose("  Which?", options)
        if a == "s":
            stop("run the migration, then run promote.py again.", 13)
        if a == "l":
            known = {p["file"] for p in pending}
            when = git("log", "-1", "--format=%cd", "--date=short", "main")
            at = git("rev-parse", "--short", "main")
            pending += [{"file": f, "written": when, "commit": at}
                        for f in files if f not in known]
            print(f"  Recorded; step 17 commits {PENDING}.")
        else:
            pending = [p for p in pending if p["file"] not in files]
    for item in [p for p in before if p["file"] not in files]:
        if yes(f"  {item['file']} was written {item['written']} ({item['commit']}) "
               "to run later. Has it been run on production and verified?"):
            pending = [p for p in pending if p["file"] != item["file"]]
        elif deployed == "deployed":
            stop(f"{item['file']} is still not run, and this promote deploys "
                 f"{SRC}. Run it now, then run promote.py again.", 13)
        else:
            print(f"  Still pending: {item['file']}")
    return pending


def step14(deployed):
    head(14, "Health check after the deploy")
    if deployed != "deployed":
        return done(14, "nothing was deployed")
    pause(14, "")
    plain = health(14)
    m = re.search(r"last deploy: (\S+)", plain)
    print(f"  Landed: last deploy {m.group(1) if m else 'unknown'}")


def step15(deployed):
    head(15, f"Verify on the real user's data at {CFG['deploy.production_url']}")
    if deployed != "deployed":
        done(15, "nothing was deployed")
        return "verified"
    print("  The deploy being up is not the close. The real user doing the")
    print("  real action is. Open Brain is written only after this step.")
    if not yes("  Verified live, on real data?"):
        a = ask("  Type DEFER to continue without it (it will be printed at "
                "the end), anything else to stop: ")
        if a != "DEFER":
            stop("verify on real data, then run promote.py again.", 15)
        return "deferred"
    return "verified"


PENDING_ROW = re.compile(r"^\| ([A-Z]{1,3}\d[A-Za-z0-9-]*) \|.*\| hash pending \|$", re.M)


# CH0006: the Inbox table in docs/BACKLOG.md: group 2 is its rows.
INBOX = re.compile(r"^## Inbox\n((?:(?!\||## )[^\n]*\n)*)((?:\|[^\n]*\n)+)", re.M)


def file_followups(text, ids):
    """CH0006. The apply script's follow-ups go into the Inbox with fresh IDs,
    Raised the day the ID is made, Source the ticket. Read from the retired
    handoff, which step 11 keeps whether the commit used it or not, so
    --no-handoff files them too; only when its ticket is one this promote
    records, so an older file adds nothing. A row with the same Item and
    Source already in the Inbox is skipped. Returns (text, the new IDs)."""
    try:
        with open(os.path.join(ROOT, HANDOFF_USED), encoding="utf-8") as f:
            h = json.load(f)
        ticket, followups = h["ticket"], h.get("followups") or []
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return text, []
    if ticket not in ids:
        return text, []
    if not followups:
        return text, []
    if not INBOX.search(text):
        print(f"  No Inbox table in {BACKLOG}; these follow-ups were NOT filed:")
        print("\n".join(f"    {f}" for f in followups))
        return text, []
    spec = importlib.util.spec_from_file_location(
        "sync_backlog_16b", os.path.join(ROOT, BACKLOG_TOOL))
    sb = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sb)
    added = []
    for fu in followups:
        if not isinstance(fu, dict):
            continue
        item = " ".join(str(fu.get("item", "")).split()).replace("|", "/")
        m = INBOX.search(text)
        rows = [[c.strip() for c in l.strip().strip("|").split("|")]
                for l in m.group(2).splitlines()]
        if not item or any(r[1:2] == [item] and r[3:4] == [ticket] for r in rows):
            continue
        try:
            new = sb.next_id(fu.get("type"), fu.get("area"), text=text)
        except ValueError as e:
            print(f"  Follow-up NOT filed ({e}): {item}")
            continue
        d = new.rsplit("-", 1)[1]
        row = f"| {new} | {item} | 20{d[:2]}-{d[2:4]}-{d[4:6]} | {ticket} |\n"
        text = text[:m.end(2)] + row + text[m.end(2):]
        added.append(new)
    return text, added


def promoted_tickets():
    """CH0121 (D2): the ticket IDs leading this promote's commit subjects
    (origin/main..main); None when origin/main is missing, so the repo cannot
    tell which commits this promote carries."""
    if not git("rev-parse", "--verify", "-q", "origin/main"):
        return None
    subjects = git("log", "--format=%s", "origin/main..main").splitlines()
    return {m.group(1) for m in map(TICKET.match, subjects) if m}


def print_unfiled_followups():
    """CH0121 (D2): with no backlog file there is no Inbox, so the follow-ups
    of a ticket this promote carries are printed, never dropped silently. An
    older handoff's are not repeated."""
    try:
        with open(os.path.join(ROOT, HANDOFF_USED), encoding="utf-8") as f:
            h = json.load(f)
        ticket, followups = h["ticket"], h.get("followups") or []
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return
    if not followups:
        return
    tickets = promoted_tickets()
    if tickets is None:      # cannot tell: print them rather than drop them
        print(f"  No {BACKLOG}; these follow-ups of {ticket} were NOT filed "
              "(no origin/main, so they may be from an earlier promote):")
    elif ticket in tickets:
        print(f"  No {BACKLOG}; these follow-ups of {ticket} were NOT filed:")
    else:
        return
    for fu in followups:
        line = (" ".join(str(fu.get(k, "")) for k in ("type", "area", "item"))
                if isinstance(fu, dict) else str(fu))
        print(f"    {' '.join(line.split())}")


def migration_parts(pending, old_pending):
    """PR4: the commit message's migration clauses."""
    parts = []
    later = [p["file"].split("/")[-1] for p in pending if p not in old_pending]
    ran = [p["file"].split("/")[-1] for p in old_pending if p not in pending]
    if later:
        parts.append("migration written, runs later: " + ", ".join(later))
    if ran:
        parts.append("migration confirmed run: " + ", ".join(ran))
    return parts


def step16b_no_backlog(pending):
    """CH0121 (sdlc-kit #20, D2): 16b for a project with no backlog file. The
    header, Shipped-row and Inbox parts have nothing to write; migration state
    is still recorded, in one commit, when it changed."""
    old_pending = read_pending()
    pending = old_pending if pending is None else pending
    print(f"  No {BACKLOG}: header, Shipped-row hash and Inbox skipped.")
    print_unfiled_followups()
    if pending == old_pending:
        return done("16b", f"no {BACKLOG} and no migration changed state")
    if branch() != "main":
        stop("expected to be on main after the merge; check out main and run again.", "16b")
    if dirty_tracked():
        stop("the tree is not clean on main; commit or restore it first.", "16b")
    pause("16b", "")
    write_pending(pending)
    if not git("status", "--porcelain", "--", PENDING):
        return done("16b", "nothing to record")
    msg = "; ".join(["Record migration state", *migration_parts(pending, old_pending)])
    rc, _ = run(["git", "add", "--", PENDING])
    rc2, _ = run(["git", "commit", "-m", msg])
    if rc or rc2:
        stop("the bookkeeping commit failed.", "16b")
    return []


def step16b(deployed, pending=None):
    """PR3. The BK1 push guard refuses a push while the backlog header names
    an older production commit than the last src/ commit on main, so the
    bookkeeping that used to follow a promote has to land before step 20.
    Done here, on main, right after the deploy is verified: the header is
    rewritten by sync_backlog.py --index --fix, every Shipped row that says
    `hash pending` gets the commit that shipped it, and one commit records
    both. A documents-or-tools promote with a pending row records that row
    against HEAD; with no pending row there is nothing to do.
    PR4: the same commit carries docs/.migrations-pending.json when step 14
    changed it (a migration recorded to run later, or one confirmed run)."""
    head("16b", "Bookkeeping on main: backlog header and Shipped-row hash, before the push")
    before = backlog_text("16b")
    if before is None:
        return step16b_no_backlog(pending)
    ids = PENDING_ROW.findall(before)
    old_pending = read_pending()
    pending = old_pending if pending is None else pending
    moved = pending != old_pending
    if deployed != "deployed" and not ids and not moved:
        return done("16b", "nothing was deployed, no row is pending and no "
                    "migration changed state")
    if branch() != "main":
        stop("expected to be on main after the merge; check out main and run again.", "16b")
    if dirty_tracked():
        stop("the tree is not clean on main; commit or restore it first.", "16b")
    # A src/ promote records the last src/ commit; a documents-or-tools
    # promote records the commit that carried the row, which is HEAD.
    src_head = git("log", "-1", "--format=%h", "main", "--", *SRC_DIRS)
    shipped = src_head if deployed == "deployed" else git("rev-parse", "--short", "HEAD")
    header_ok = production_hash() and git("rev-parse", production_hash()) == git("rev-parse", src_head)
    if header_ok and not ids and not moved:
        return done("16b", f"header names {src_head} and no row is pending")
    pause("16b", "")
    if not BACKLOG_TOOL:
        stop("sdlc.toml has no [backlog] tool to rewrite the header with.", "16b")
    rc, _ = run([PY, BACKLOG_TOOL, "--index", "--fix"], capture=True)
    if rc:
        stop("sync_backlog.py --index --fix did not pass; read its output.", "16b")
    text = read(BACKLOG)
    text = PENDING_ROW.sub(lambda m: m.group(0)[:-len("| hash pending |")] + f"| `{shipped}` |", text)
    # CH0006: the apply script's follow-ups ride in the same commit.
    text, added = file_followups(text, ids)
    with open(os.path.join(ROOT, BACKLOG), "w", encoding="utf-8") as f:
        f.write(text)
    if PENDING_ROW.search(text):
        stop("a `hash pending` row survived the rewrite.", "16b")
    diff = [l for l in git("diff", "--", BACKLOG).splitlines()
            if l[:1] in "+-" and not l.startswith(("+++", "---"))]
    print("\n".join("    " + l[:110] for l in diff))
    write_pending(pending)
    files = [BACKLOG] if diff else []
    if git("status", "--porcelain", "--", PENDING):
        files.append(PENDING)
    if not files:
        return done("16b", "nothing to record")
    what = ", ".join(ids) if ids else "the promote"
    # PR4b: production only moves on a deploy; otherwise name main's commit.
    where = (f"production at {shipped}" if deployed == "deployed"
             else f"main at {shipped}, nothing deployed")
    parts = [f"Record {what} as shipped: {where}" if diff
             else "Record migration state"]
    parts += migration_parts(pending, old_pending)
    if added:
        parts.append("inbox: " + ", ".join(added))
    msg = "; ".join(parts)
    rc, _ = run(["git", "add", "--", *files])
    rc2, _ = run(["git", "commit", "-m", msg])
    if rc or rc2:
        stop("the bookkeeping commit failed.", "16b")
    return added

def step16c(deployed):
    """AC3 (ai-coach, 14 Oct). CLAUDE.md says a change that reduces a design
    count re-records docs/.design-baseline.json; after RD6 it was stale by 24
    violations because nobody ran it. Done here, on main, after step 17: the
    baseline is re-recorded and committed only when every count is at or
    below the recorded one, so this step can tighten the gate and never
    loosen it. A count that rose stops the promote, as static_checks would
    have earlier."""
    head("16c", "Design baseline ratchet: re-record docs/.design-baseline.json if counts fell")
    if deployed != "deployed":
        return done("16c", f"no {SRC} change in this promote")
    if branch() != "main":
        stop("expected to be on main; check out main and run again.", "16c")
    if not DESIGN_BASELINE:
        return done("16c", "no design baseline in sdlc.toml")
    path = os.path.join(ROOT, DESIGN_BASELINE)
    try:
        old = json.loads(read(DESIGN_BASELINE))
    except Exception:
        stop(f"{DESIGN_BASELINE} is missing or unreadable.", "16c")
    pause("16c", "")
    rc, _ = run([PY, CFG["report.design_checker"], "--write-baseline"], capture=True)
    new = json.loads(read(DESIGN_BASELINE))
    rose = [k for k in old if new.get(k, 0) > old[k]]
    if rose:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(old, f, indent=2)
        stop(f"a design count rose ({', '.join(rose)}); the old baseline was restored.", "16c")
    if new == old:
        return done("16c", "no count fell; baseline unchanged")
    fell = ", ".join(f"{k} {old[k]} -> {new[k]}" for k in old if new.get(k) != old[k])
    print(f"  {fell}")
    rc, _ = run(["git", "add", "--", DESIGN_BASELINE])
    rc2, _ = run(["git", "commit", "-m", f"Record design baseline: {fell}"])
    if rc or rc2:
        stop("the baseline commit failed.", "16c")


def step16():
    head(16, "Back to a safe state: dev, level with main")
    if branch() == "dev":
        return done(16, "on dev")
    pause(16, "")
    if branch() != "dev":
        rc, _ = run(["git", "checkout", "dev"])
        if rc:
            stop("could not check out dev.", 16)
    # PR3: step 17 commits the bookkeeping on main; dev follows it here so
    # the push in step 20 sends the same history on both branches.
    if not same("dev", "main"):
        rc, _ = run(["git", "merge", "--ff-only", "main"])
        if rc or not same("dev", "main"):
            stop("dev could not fast-forward to main.", 16)


def step17():
    head(17, f"Push dev and main to GitHub, clear promoted backups and {CFG['project.scratch']}, then the state report")
    pause(17, "")
    for b in ("dev", "main"):
        rc, _ = run(["git", "push", "origin", b])
        if rc:
            stop(f"push of {b} failed. If the network is down, run promote.py "
                 "again when it is back; nothing else is pending.", 17)
    # CB1: after the push, so a backup goes only once its original is on main
    # and off this machine. In-process here; by hand it is a line of its own.
    rc, _ = run([PY, os.path.join(HERE, "clean_backups")])
    if rc:
        print("  clean_backups did not finish (output above). Nothing is lost; "
              f"run it again on its own line: {kit_cmd('clean_backups')}")
    clear_scratch()
    run([PY, os.path.join(HERE, "pre_promote.py"), "--quiet"])


SCRATCH = CFG["project.scratch"]


def clear_scratch():
    """CH0104-TOOL-2612081858: dry-run copies, flake measurements and phased
    E2E state live in the scratch folder (sdlc.toml [project] scratch). Step 20 clears it after the push,
    so nothing unpushed depends on it: never a symlink, and never a folder
    that holds this repo or sits inside it."""
    path = os.path.expanduser(SCRATCH)
    if not os.path.lexists(path):
        print(f"  {path}: nothing to clear.")
        return
    if os.path.islink(path) or not os.path.isdir(path):
        print(f"  Left {path}: it is a symlink or not a folder. Clear it by hand if it should go.")
        return
    real, root = os.path.realpath(path), os.path.realpath(ROOT)
    if root == real or root.startswith(real + os.sep) or real.startswith(root + os.sep):
        print(f"  Left {path}: it holds this repo or sits inside it ({ROOT}).")
        return
    try:
        shutil.rmtree(path)
    except OSError as e:
        print(f"  Could not clear {path} ({e}). Nothing is lost; clear it by hand.")
        return
    print(f"  Cleared {path}.")


def closing_line(deployed, added=()):
    """PR4. Step 22 stays on every promote: CLAUDE.md, After a ship, wants a
    record of every production ship, tooling included. CH0006: it names the
    Inbox rows step 17 filed, which the entry cites by ID."""
    if deployed == "deployed":
        line = "  Next: step 22, Open Brain, after step 16 is true."
    else:
        line = "  Next: step 22, Open Brain (nothing deployed, no step 16 to wait for)."
    if added:
        line += ("\n  Step 17 filed the follow-ups in the Inbox as " + ", ".join(added)
                 + "; the entry names them by these IDs only.")
    return line


# -------------------------------------------------------------------- main
def main():
    if not sys.stdin.isatty():
        print("promote.py is interactive and runs in Terminal only.")
        sys.exit(2)
    os.chdir(ROOT)
    b = branch()
    if b not in ("dev", "main"):
        stop(f"on '{b}'; promote from dev (or main, when resuming).")
    print(f"{CFG['project.name']} promote: DEPLOY_CHECKLIST.md steps 6 and 10-20.")
    print(f"  branch {b}, HEAD {git('rev-parse', '--short', 'HEAD')}; "
          f"build.py picks the database (CH0087-OPS-2611180920)")
    print("  Each step waits for Enter. q stops. A failure stops everything after it.")

    step5()
    reviewed = step9b() or []
    step10(reviewed)
    step11()
    deployed = step12()
    pending = step13(deployed)
    step14(deployed)
    fifteen = step15(deployed)
    added = step16b(deployed, pending) or []
    step16c(deployed)
    step16()
    step17()

    print(f"\n{'=' * 70}\n  Promote complete: main at "
          f"{git('rev-parse', '--short', 'main')}, back on dev.")
    if fifteen == "deferred":
        print("  DEFERRED: step 16, verify on real data. Do it before Open Brain.")
    print(closing_line(deployed, added))
    print("=" * 70)


if __name__ == "__main__":
    main()
