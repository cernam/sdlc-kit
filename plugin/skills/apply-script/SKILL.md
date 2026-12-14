---
name: apply-script
description: Write a verify-then-write Python apply script for a change to this project. Use whenever a change to a gate file, a governing document or the database is being prepared for the owner to run themselves. Do not use it for an ordinary edit under src/ or tests/.
---

# Writing an apply script

The rules are in `CLAUDE.md` under Working method, Apply scripts. Read that
section first; it is the authority. This skill is the working checklist, and
`template.py` beside this file is the skeleton to start from.

## When a script is needed

Edits to `tools/`, `build.py`, `run_tests.py`, `pre_promote.py`, `githooks/`,
`.claude/`, the governing documents and the baseline files prompt for approval
by design. For those, and for anything touching the database, write a script
that the owner runs. Ordinary edits under `src/` and `tests/` are made directly,
not through a script, after quoting the lines to be changed.

## The checklist

1. **Docstring first.** What changes, why, what is deliberately not touched,
   and how to revert. The owner reads this before running anything.
2. **Refuse to run twice.** Detect the applied state and abort.
3. **Count every anchor.** Read the real file for the exact text. An anchor
   that appears zero or several times aborts. No fuzzy matching.
4. **Measure before you write.** Record the governance findings and the
   backlog drift report first, and compare afterwards. Never assert a fixed
   number: `check_governance.py` prints `CLEAN` when there are no findings and
   `N finding(s); M blocking` otherwise, and the count depends on the folder
   name.
5. **Post-check both ways.** What must now be present, what must now be gone,
   and what must have survived. Match the asserting form of a phrase; a
   correction often quotes the words it corrects.
6. **Revert on any failed check** and print that you did.
7. **Run the repo's own checks at the end**: `tools/static_checks.py` must
   print PASSED. For a rule you claim blocks something, prove it with a
   mutation: break the thing, watch the check fail, restore it.
8. **Dry-run with the real checks in a fresh copy made by this line, twice: the second run must refuse.** `promote.py` clears it at step 20 (CH0104).
   `cd WORKSPACE && mkdir -p SCRATCH && rsync -a --delete WORKSPACE/ SCRATCH/REPO_FOLDER/`
   with WORKSPACE, SCRATCH and REPO_FOLDER read from sdlc.toml [project] workspace, scratch
   and repo_folder (sdlc-kit, CH0108).
9. **Name the commit.** Test the subject against `TICKET` in
   `tools/sync_backlog.py`. A commit that touches anything besides
   `docs/BACKLOG.md` and `docs/plans/` is scanned for a ticket id and will
   demand a Shipped row.
10. **Back up into the folder; print the cleanup on its own line.** Use
    `backup()` from the template, after the checks that need no backup and
    just before the write; register the undo in `_UNDO` before writing, so a
    failure anywhere after it restores the file and removes the set (sdlc-kit
    #33): one folder per run under .claude/.backups,
    each file at its relative path, never beside the original. After the
    NEXT block print `tools/clean_backups` as a line of its own, never at
    the end of a chain. `promote.py` runs it at step 20; `pre_promote.py`
    flags backups until they are gone.
11. **File yourself and hand off (PR5).** A script that changes a gate, a
    governing document or the database calls `check_destination()` in
    pre-flight and `finish()` last: it moves itself into `docs/plans/`,
    prints its diff, and writes the step-11 files, the message and the step 10
    findings it expects for `promote.py`. Only untracked-type findings
    (pre_promote.py sections 4 and 7) can be expected. If the change itself
    causes a finding that means something is broken (a receipt FAIL, say),
    `finish()` refuses and reverts. A permission change (section 13) is
    applied and handed off, and `finish()` prints that step 10 will show it and
    ask the owner to confirm they reviewed it; the approval goes into the commit
    body (PR5b, CH0003). What the change leaves undone goes in
    `finish(..., followups=[{"type", "area", "item"}])`; `promote.py` step 17
    files each in the backlog's Inbox with a fresh ID (CH0006).

## Handing it over

Give the owner one command, `python3 apply_<id>_<what>.py`, and then
`python3 promote.py`: the script files itself, prints its diff and leaves the
step-11 answers in the handoff file, so there is nothing to paste. A
transient script has no `finish()`; for it give the step-11 files and message
as before, and it is deleted after the promote.

No destructive command (`rm`, `git restore`, `git reset`, `git checkout --`)
ends a chain: cut short in a paste it acts on a shorter path, which is how
`.claude/lessons.md` was deleted on Oct 23. Check a cleanup line before
printing it: `python3 tools/test_clean_backups.py "<the line>"`.
