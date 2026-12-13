---
name: handoff
description: Staging handoff for this project. Runs the checks, the draft deploy with the E2E suite and the state report, then writes the CHECKPOINTS block and the promote commands for the owner to run.
disable-model-invocation: true
---

# Staging handoff

You are at the end of the build zone. Your job is to bring this change to one
approval point and stop there. `DEPLOY_CHECKLIST.md` is the only authority on
the sequence; nothing here overrides it.

The promote steps are denied to you in `.claude/settings.json`: the
commit, the merge, the production deploy and the push. Do not
attempt them, and do not look for another route. You prepare them; the owner runs
them in Terminal.

## 1. Confirm the starting state

Run `git branch --show-current` and `git status --short`. You must be on
`dev`. If not, stop and say so.

List the files this change touched. If nothing under `src/` changed, say that
no draft deploy is needed, skip steps 3 and 3a, and note in the
report that checklist
steps 5 to 8 and 13 to 16 do not apply.

## 2. Static checks

Run `python3 tools/static_checks.py`. It must print PASSED. If it fails, fix
the cause on `dev` and run it again. Never edit a gate file to get past it.

## 3. Draft deploy and the E2E suite

Run `python3 build.py --deploy-draft`. It deploys a draft and runs the full
suite against it, about four minutes.

If the suite is red, read `tests/test-results/results.json` and the screenshot
for each failing test, then classify each failure using `tests/RUBRICS.md`
Part 1: a real defect (fix the code), a behaviour that legitimately changed
(update the test), or a flake (say so, with the evidence). Fix and rerun.
Do not hand off a red suite.

## 3a. Read receipt

Every edit under `src/` or `tests/` needs a receipt, written BEFORE the edit:
`.receipts/<ticket>.md`, where the ticket is the id in
`docs/plans/ticket-<id>-plan.md`. It holds each file path and the exact lines
to be changed, copied from the file (for an addition, the line it follows).
`tests/` means every path under it, `tests/RUBRICS.md` and other `.md` files
included (missed on TP2 and TP4). Before the first edit, list the files from
the plan's "What changes" and check the receipt names each one.
Run `python3 tools/check_receipt.py <ticket>`.

PASS, or n/a because nothing under `src/` or `tests/` needs one: go on, and
copy the PASS line and the TIMING line into the report.

FAIL: do not argue with it and never edit the checker. Reopen each file it
names and the plan section, copy the real lines into the receipt, and run it
again. If the quote shows the edit rested on text that is not in the file, fix
the code first. Two attempts at most; after a second FAIL, stop the handoff
and tell the owner what the checker said.

TIMING: LATE means the receipt was written after the edit. It is not a
failure, but say so in the report: a late receipt is a miss to disclose, not a
pass to hide. Write why on one line of the receipt, `LATE because: <reason>`,
at least 10 characters, naming what was added after which edit; the checker
then prints `LATE REASON:`. Since RR2 the same check runs inside
`pre_promote.py` (section 10) at promote step 10: FAIL stops the promote. A
LATE with its reason is shown above `Reviewed? continue`, and y records it in
the commit body (CH0005); a LATE with no reason stops a promote that uses a
handoff and is asked without one. Accepting it is the owner's decision either way.

## 4. Independent review

Hand the change to the project subagent named `reviewer`, defined in
`.claude/agents/reviewer.md`. It is a subagent, not a skill: do not use the
built-in `review` skill in its place, and do not write the review yourself. If
the subagent cannot be started, say so and stop the handoff.

The reviewer can read files but cannot run git. Give it the list of files the
change touches, from `git diff --stat`, the CHECKPOINTS block if one has
been drafted, and the receipt checker's output from step 3a.

Report every BLOCKER, WARNING and NIT and the verdict line exactly as given;
categories it found clean can be summarised in one line. A DO NOT SHIP verdict
stops the handoff.

## 5. State report

Run `python3 pre_promote.py --quiet` and include any finding it prints.

## 6. The handoff report

Write these sections, in this order:

**Result.** The draft URL, the suite counts (passed, failed, skipped) and the
static-checks result, each copied from the actual output. A step you did not
run is reported as not run.

**CHECKPOINTS.** Open each file and quote it. The format and its four
properties are in `CLAUDE.md` under Working method. One line each for:
`tests/RUBRICS.md` Part 1 (test decision: new, updated, or none and why),
Part 2 (security surface or not), Part 3 (accessibility surface or not), and
`docs/DESIGN-SYSTEM.md` (identity values and scales). Each line carries the
file, the line number you read, the decision, and the sentence it rests on in
quotation marks. Add the screenshot path if an interactive state was added or
changed. Never write a line from memory. The block lives in the plan under
`## CHECKPOINTS`, written before the ship: the ship refuses a plan without it,
or with a quote not found within two lines of the line cited; each quote on
its own line below its reference (CH0116-TOOL-2612111131, CH0120-TOOL-2612121311).

**Receipt.** The checker's PASS (or n/a) line and its TIMING line, copied
from the output. If it failed at any point, one line: what failed, why, what
you did, and whether the final receipt was ON-TIME or LATE. If nothing under
`src/` or `tests/` changed, say so.

**Corrections.** Every correction you made to your own work in this session,
one line each, in this form:
`CORRECTION: <what went wrong, naming the file or step> | <what you did> | <why it matters, in the owner's terms> | LESSON: <none | existing: the lesson | proposed: "the line">`
If there were none, write "Corrections: none". A proposed lesson waits for
The owner's yes; never add one yourself.

Every `tools/restore_backup` run is a correction. Paste the CORRECTION line
it printed and fill in its last two fields. `pre_promote.py` section 12 lists
each restore since the last promote, so one missing here shows (RB1).

**Follow-ups.** Anything this change leaves undone, one line each with its
type and area. When an apply script carries the change they are its
`finish()` follow-ups, and `promote.py` step 17 files them in the backlog's
Inbox; otherwise the owner raises each with `--next-id`. Never only in Open
Brain (CH0006). If there are none, write "Follow-ups: none".

**What the owner must do by hand.** Step 6, the click-through on the draft URL,
naming the screens this change affects. Step 16, the check on real data.

**Promote commands.** The owner runs `python3 promote.py`, which walks steps 6
and 10 to 20 of `DEPLOY_CHECKLIST.md`; read them now. Hand over what it asks
for at step 11: the files to stage, by path, never `-A`; and the commit
message, one line, saying why and stating the test decision, led by the
ticket ID only when this commit ships the ticket (the `sync_backlog.py`
lesson in `.claude/lessons.md`). If it ships a ticket, give the owner step 9,
`python3 tools/ship.py <ID>`, which writes the Shipped row and the handoff; Claude
Code does not edit `docs/BACKLOG.md`. The commit check, the state report at
step 10 and the hash at step 17 are `promote.py`'s own; do not restate them. Steps
13 to 16 are decided by `promote.py` from the repo (PR4); name any migration
file this change adds, and whether it runs now or later. When the apply
script left a handoff file (PR5), say so instead of printing the step-11
answers: `promote.py` shows them for one Enter.

Never end a chained command with `rm`, `git restore`, `git reset` or
`git checkout --`: cut short in a paste it acts on a shorter path. Cleanup
is a line of its own, `tools/clean_backups`, and `promote.py` runs it at
step 20. If `promote.py` cannot run, print the checklist's own chains
instead.

Then stop. Do not record anything in Open Brain; that comes after the promote.
