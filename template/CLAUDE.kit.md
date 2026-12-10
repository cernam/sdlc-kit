# CLAUDE.kit.md
<!-- sdlc-kit: the kit's working method, copied from Smart CRM CLAUDE.md at 2f6513e (CH0108 step 7). A project's CLAUDE.md imports this file and keeps its own product, facts and code guardrails (D14). -->

## Read these first

- **`SDLC.md`** — the development process, the three safety zones, the loop.
- **`DEPLOY_CHECKLIST.md`** — the exact step-by-step for every deploy.
- **`tests/RUBRICS.md`, Part 1** — when a change needs an E2E test, and how to add one.
  The suite (`tests/e2e/`, Playwright) is the regression safety net.
- **`tests/RUBRICS.md`, Part 2** — when a change touches a security surface, and what
  to verify. RLS is the boundary that matters; the publishable key is public
  by design.
- **`tests/RUBRICS.md`, Part 3** — the WCAG 2.1 AA baseline and what to check when
  a change adds a control, input, modal, or color. Contains the verified
  contrast table.
- **`docs/DESIGN-SYSTEM.md`** — the visual standard: the identity values that
  are fixed, the token scales, component rules, and the mobile acceptance
  criteria. Read it before any change to `src/styles.css` or to markup. Its
  evidence is `docs/archive/UI-AUDIT-2026-09-26.md`, which is **frozen** — read that
  for *why*, never for the rules. Contrast ratios stay in
  `tests/RUBRICS.md`; the design system points at that table rather than
  keeping a second one.
- **`.claude/lessons.md`** — the active lessons: mistakes already paid
  for, one per line. A hook prints it at the start of a Claude Code
  session; where there is no hook, read it before the first edit. A lesson
  leaves the file when a check enforces it, and its history stays in Open
  Brain.

Follow them. Do not invent a different process.


## Working method

How a change is planned, built and proven. This section has no gate authority;
`DEPLOY_CHECKLIST.md` is the only one. It replaces the SDLC playbook, which is
kept unedited at `docs/archive/SDLC-PLAYBOOK.md` for its history.

### Before any code

Every change enters as a ticket. Going forward only: existing IDs keep their
names and nothing is renumbered (CH0001, 23 Oct 2026).

**The ID is <TYPE><NNNN>-<AREA>-<YYMMDDhhmm>**, for example
`EN0043-DASH-2610231453`.

- TYPE: `DF` defect, `EN` enhancement, `CH` process, tooling or docs change.
- NNNN: one counter across all three types, from 0001. The next number is the
  highest in `docs/BACKLOG.md` plus one; `python3 tools/sync_backlog.py
  --next-id <TYPE> <AREA>` prints the whole ID. A withdrawn ticket keeps its
  number, and its row, marked Withdrawn.
- AREA, the primary area only: AUTH, DASH, ACCT, ACT, RPT, AI, MAP, DATA, API,
  UI, TEST, TOOL, DOC, OPS. Other areas go in ALSO AFFECTS.
- The timestamp is the creation time in Central time, set once.
- A commit that only records state in `docs/BACKLOG.md` (Shipped rows, their
  hashes, the header, a `tools/triage.py` move) is bookkeeping and needs no ID. Any other change,
  including new evidence or scope in a backlog row, gets one (CH0004).
- Anything not done lives in `docs/BACKLOG.md`. It enters the Inbox when it
  is raised, one line with an ID from `--next-id` (`tools/triage.py add`
  writes the row), and gets the full template only when it is picked up. The
  Monday review triages the Inbox with `tools/triage.py` (add, edit, plan,
  park, withdraw, reorder; CH0010), and batches: every move runs with
  `--no-commit`, then the line the last one prints commits docs/BACKLOG.md
  once for the whole review (CH0084-DOC-2611170640).
  A single move outside the review, run in Terminal without `--no-commit`,
  commits docs/BACKLOG.md alone and pushes dev; inside Claude Code it only
  prints that line. `tools/triage.py` stays off the allow
  list, because Claude Code's approval prompt is the boundary for its commit
  and push; if it is ever allow-listed it must join `WRITE_CAPABLE` in
  `pre_promote.py` (CH0018). The next promote's merge carries a move to main,
  `tools/triage.py list` shows the triage tables, and `tools/triage.py help`
  lists every command with an example (CH0011). The owner decides what is
  worked on and in what order; no check enforces the order or blocks an edit
  to the list. Deleting an item means withdrawing it: the row keeps its
  number, so the sequence has no gap. `pre_promote.py` section 14 lists a row
  older than seven days, and `promote.py` step 10 shows it as a notice, never a
  stop. An apply script names what it leaves undone in `finish()`'s
  follow-ups, and `promote.py` step 17 files them. An Open Brain entry may
  mention open work only by its backlog ID (CH0006).

`docs/BACKLOG.md` stays the index. The full ticket sits at the top of
docs/plans/ticket-<id>-plan.md, in this template. A field marked (defects)
or (enhancements) is filled only for that type.

    ID:                  <TYPE><NNNN>-<AREA>-<YYMMDDhhmm>
    TITLE:               one line
    TYPE:                DF defect | EN enhancement | CH process/tooling/docs change
    AREA:                the primary area, one of the list
    ALSO AFFECTS:        other areas from the list, or none
    LAYERS:              UI | App logic | Database | Backend function | Tests | Tooling | Process/docs
    FILES:               the files and sections it changes
    FOUND BY:            User in production | Testing before production (E2E, staging,
                         click-through) | Review or audit | Process miss      (IEEE 1044)
    SEVERITY (defects):  S1 critical: data loss, app down, security
                         S2 major: feature broken, no workaround
                         S3 moderate: workaround exists
                         S4 minor: cosmetic                                  (IEEE 1044)
    PRIORITY:            P1 now | P2 next | P3 scheduled | P4 parked
    QUALITY GOAL (enhancements): Functionality | Usability/accessibility | Reliability |
                         Performance | Security | Maintainability | Compatibility  (ISO/IEC 25010)
    CHANGE RISK:         Low | Medium | High, with one line on why       (ITIL 4)
    PROBLEM:             the friction or failure, in one sentence
    OBSERVED (defects):  what happened
    EXPECTED (defects):  what should have happened
    STEPS (defects):     how to reproduce
    ENVIRONMENT (defects): production or staging, device/browser, app version  (ISO/IEC/IEEE 29119-3)
    USER STORY:          As <user>, when I ____, I want ____, so that ____.
    IN SCOPE:            ...
    OUT OF SCOPE:        ...
    ACCEPTANCE EXAMPLES: 2-3 concrete input -> expected-output pairs
    DATA TOUCHED:        which Supabase tables / columns, or none
    ROLLBACK:            how to undo it if it goes wrong                  (ITIL 4)
    LINKS:               related tickets, Open Brain entries, commits
    STATUS:              Open | Planned | Shipped <hash> | Withdrawn <date>: <reason>

AREA is the main part of the app affected; LAYERS is what kind of change it
is (UI, backend, process). The ID carries AREA only.

Below the fields, a plan that will ship carries three headings
`tools/ship.py` reads at the ship step (CH0079). The tool refuses to run
without them, so they are written with the plan and corrected during the
build instead of being typed into a script afterwards:

    ## Commit subject
    one paragraph that begins with the lead ID; a co-shipped ID follows a "; "

    ## Shipped rows
    - <ID> | the Shipped-table text for that ID, with no other pipe character

    ## Follow-ups
    - TYPE AREA what is left undone        or the single word: none

- An idea without acceptance examples is parked, not built. So is anything
  waiting on a user's answer; building on assumed requirements is how rework
  happens.
- **Plan before code.** The plan names the files and sections to be touched
  and nothing else, any schema change as a migration draft, the ordered steps,
  and the risks, including declaration order (the TDZ crashes). Code is
  written only against a plan the human has approved. For a visible change
  the plan also names **the capture that shows the changed element**: an
  existing rendered state, or a new one the build adds. A pixel diff over
  captures that never contain the change certifies nothing (AC1, 14 Oct).
- **Data first.** If the ticket touches Supabase, the migration SQL is written
  and reviewed before any UI work.
- **One ticket, one fresh session.** Load this file, the approved plan and the
  code sections the plan names. Do not carry one ticket's context into
  another.
- Open Brain is written only after the change is promoted
  (`DEPLOY_CHECKLIST.md` step 22). Until then, state that must survive a
  session lives in the plan file under `docs/plans/`.

### Apply scripts

A change to a gate file, a governing document, the database or a large
mechanical sweep lands through a Python apply script, never a hand edit.
Ordinary edits under `src/` and `tests/` are made directly, after writing a
read receipt that quotes the exact lines to be changed;
`tools/check_receipt.py` checks it at handoff. The rules below apply to every
script.

- **Idempotency guard.** Abort if the change is already present.
- **Exact, counted anchors.** A count that differs from the expected one
  aborts. No fuzzy matching.
- **A timestamped backup** of each file before writing, tagged with the
  ticket, in its own folder under .claude/.backups at the file's relative
  path, never beside the original: a backup whose name begins with a
  tracked file's name turns a truncated `rm` into deleting the real file.
- **Post-checks in both directions.** Assert what must now be true and what
  must still be true. Match the asserting form of a phrase, not the bare
  words; a correction often quotes what it corrects.
- **Compare against a baseline measured before the write**, not against a
  fixed number. A report that is clean has a different shape from one with
  findings, and a check must read both.
- **Revert on any failed check**, and say so.
- **Dry-run in `~/smart-crm-scratch/smart-crm`**, made by the apply-script
  skill's one line, with the real checks rather than stubs; step 20 clears it.
- **Silence is a failure.** A script that exits 0 having printed nothing did
  not run.
- **Who runs it.** The owner runs every apply script in Terminal. Claude writes
  it, dry-runs it, delivers it to the repo root, and changes nothing else in
  the working tree. After delivery Claude verifies the file's checksum on
  disk; the delivery tool can report success and leave old bytes. A script
  that must be kept files itself into `docs/plans/` when it succeeds and
  leaves the step-11 files and message for `promote.py` in a gitignored
  handoff file (PR5), so the handover is one command.
- **The ship step is one command, not a script per ticket.** After the
  build, `python3 tools/ship.py <LEAD_ID> [CO_ID ...]` bumps the version
  when `src/` changed (DF and CH patch, EN minor; `--version` overrides),
  moves the ticket's row(s) to Shipped and writes the handoff, reading the
  subject, the rows and the follow-ups from the plan's three headings and
  the changed files from git. It refuses before writing when an input is
  wrong and restores every file when a check fails after. No
  `apply_<ticket>_ship.py` is written any more (CH0079; proof:
  `tools/test_ship.py`).
- **Commands are handed over chained with `&&`**, so a failed script cannot be
  followed by a commit, a merge or a push. A destructive command (`rm`,
  `git restore`, `git reset`, `git checkout --`) never ends a chain: cut
  short in a paste, it acts on a shorter path. Cleanup is a line of its own,
  `tools/clean_backups`; `tools/test_clean_backups.py` proves no cut of it
  can touch a tracked file.
- A script that changes the database, a gate or a governing document is
  committed to `docs/plans/` as the record of what was approved. Any other
  script is deleted once the change is in production; `promote.py` clears
  the backups at step 20 with `tools/clean_backups`.

### CHECKPOINTS

The staging handoff ends with this block, and the promote does not begin
without it:

    CHECKPOINTS
      tests/RUBRICS.md:41        new E2E test - yes, Picker replaces a select
                                 "any change to a form control's markup"
      tests/RUBRICS.md:18       security surface - no
                                 "no new network call, no RLS-relevant column"
      tests/RUBRICS.md:63  accessibility - yes, new interactive widget
                                 "non-text contrast of UI components: 3:1 min"
                                 screenshot: the ui-states folder
      docs/DESIGN-SYSTEM.md:112  identity values - untouched, radius on scale

The line numbers above are illustrative; real ones come from the files on the
day. Four properties make it work:

1. **A line number.** It forces the file open.
2. **A quote.** It cannot be produced from memory and can be checked in
   seconds. This is the field that carries the weight.
3. **A decision, not a summary.** Yes or no, and what follows from it.
4. **A screenshot path** whenever the change adds or alters an interactive
   state.

On a missing or unquoted line the human sends it back rather than reading the
diff. Reading the diff hands the work back to the reviewer, which is the cost
the block exists to avoid.

### After a ship

Within a day of a production ship:

1. Record it in Open Brain: what shipped, what the checks caught, anything a
   person caught that a check should have, and the Corrections from the
   handoff.
2. Close the loop on each correction, in five moves. **Detect**: the one-line
   CORRECTION, from Claude or from a person. **Correct**: fixed in the same
   session. **Root cause**: one sentence on which rule or check did not stop
   it, or did not exist. **Prevent**: the smallest fix that removes the chance of the
   miss. Best is to make the right action automatic or a single command,
   so nobody has to remember it, with a check behind it as the backstop.
   After that, a check beats a rule in this file, and a rule beats a lesson
   in `.claude/lessons.md`; the same kind of miss twice means at least a
   lesson. Before proposing a check or a rule, ask two questions: can the
   tool just do this, and at what moment does the owner act? Claude proposes a
   lesson and it
   is added only when the owner says yes. **Verify**: the next three tickets of
   the same kind of work show no repeat, and Open Brain is searched for the
   miss type before it is called fixed. A lesson leaves `.claude/lessons.md`
   when a check enforces it and three tickets have run clean; its history
   stays in Open Brain.
3. Update `docs/BACKLOG.md` so the next session starts from the true state.

---

## How work happens here

Tickets are written collaboratively (with the human + the planning/review
partner) BEFORE code — scope IN/OUT, verify steps, loop. Decisions and history
live in **Open Brain**, not GitHub Issues. When unsure, ask or check Open Brain
/ the relevant doc rather than guessing.
