# Deploy Checklist
<!-- governance: layer=3 role=EXECUTION enforcer=self -->

> **Layer 3 — EXECUTION. This file is the only gate authority.**
> Nothing green here, nothing ships. No other document may define a gate,
> add a step, or reorder these — `SDLC.md` holds the policy and
> `CLAUDE.md` the working method, and neither overrides a step below.
> When a gate changes, it changes here first. The documents and their roles
> are listed in `SDLC.md`.

Run through this before every production deploy. ~3–5 minutes.
The two crashes that hit a user (undefined prop, status black-screen)
would BOTH have been caught at step 6 (the click-through).

Three safety zones govern this checklist:
- **Code** → automated gates (static_checks, and smoke_test once wired) hard-block the deploy.
- **Database** → always manual and reviewed. Never automated.
- **Credentials** → `build.py` writes the target environment's values into the page and refuses a page carrying the other environment's (CH0087-OPS-2611180920), and static check 9 blocks a Supabase URL or key in `src/app.jsx`. There is nothing to switch and nothing to grep (CH0088-OPS-2611180922).

---

## Pre-flight (start of session)

- [ ] **1. On dev.** `git checkout dev`. The database is not in `src/app.jsx`: `build.py` writes it into the page for the environment it builds (CH0087-OPS-2611180920).
- [ ] **2. Plan gate, with the coach (AC5, 14 Oct).** Once the plan is written and before the owner approves it, Claude runs `/ai-coach before <ticket>` and shows the coaching with the plan; the owner approves both in one reply. The coaching never changes a project file; a tip that implies a process change is a ticket for the owner to open.
- [ ] **3. Clean tree.** `git diff --stat` shows nothing but this ticket's own edits (no stray edits).

## Build & verify on staging

- [ ] **4. Static checks pass.** `python3 tools/static_checks.py` → PASSED. (Also gated inside `build.py --deploy`.)
- [ ] **5. Deploy the draft — this now runs the E2E suite.** `python3 build.py --deploy-draft`
  The build prints `Environment: STAGING`, and after the deploy it fetches the served draft: it must carry the staging project and not production's, or the run stops before the suite (CH0087-OPS-2611180920).
  Progress shows as one updating line (`E2E  47/200  24%  elapsed 0:41  failed 0`) with each
  failure named as it happens (TP3); `python3 run_tests.py staging <url> --verbose` gives the
  per-test list. **Never pipe the deploy through `tail`**: it holds every line back until the end.
  deploys, reads the draft URL out of the netlify output, and runs
  `run_tests.py staging <that url>` — both viewports, 4 workers in parallel,
  about 2 minutes. It relies on Supabase staging, Authentication, Rate limits, 'Rate limit for token refreshes' = 1000 per 5 min per IP (was 150);
  if sign-ins fail with 429s, check that value first (a staging refresh can
  reset it). Each worker signs in as its own staging user (`TEST_USER_EMAILS`
  in `tests/.env`, TP2), so a red is real; the old "count mismatch, re-run
  once" rule is gone. If the runner prints only one test user, the list is
  missing from `tests/.env` and the workers share a user again. Open the
  draft URL it prints.
  **Red exits non-zero and the draft stays up.** The failure is left in
  `tests/test-results/results.json` with a screenshot and trace per failing
  test, so it can be read rather than guessed at; `cd tests && npx playwright
  show-report` is the human view. `--no-tests` skips the suite deliberately.
  **The production deploy at step 13 is NOT gated on this.** The gate belongs
  on a draft, which serves nobody; nothing may stand between a user and a fix.
- [ ] **6. Manual click-through (draft URL).** Visit EVERY screen — this is where render crashes hide:
  `promote.py` first checks that the last E2E run is the full staging suite as `run_tests.py` ran it (`build.py --deploy-draft` runs it), on the latest draft it deployed, with `src/` unchanged since that draft was built; a direct single-spec Playwright run, an older draft or a later edit stops this step (CH0090-TOOL-2611181905, CH0094-TOOL-2611191029).
  - [ ] Dashboard loads (funnel renders, needs-attention shows)
  - [ ] Accounts list loads, scrolls, search + status/tier filters work
  - [ ] **Open a record** — detail view renders (crashes hide here)
  - [ ] Status dropdown + the (i) definition popover work on the record
  - [ ] Activity timeline shows; log a test note
  - [ ] Reports view renders
  - [ ] Settings opens (incl. Recently Deleted)
- [ ] **7. Migration (ONLY if this ticket touches the DB).** Run the reviewed SQL file in the **staging** Supabase SQL editor. Confirm the verification SELECTs (column exists; counts correct). *Never auto-run — write → review → run manually.*
- [ ] **8. Data health (ONLY if this ticket touches the DB).** Run section 6 of `tools/smart-crm-test-queries.txt` against **staging** — confirm 0 bad-status / bad-tier / missing-name rows. *(Skip for display-only / code-only tickets that don't alter data.)*

## Promote to production

**Steps 6 and 10 to 20 are walked by `python3 promote.py`.** It prints each
step and its exact command, waits for Enter, stops at the first failure and
names it, and when run again skips the steps the repo shows are already done.
The steps below are its definition, and the fallback if it cannot run. It is
interactive and denied to Claude Code. Added Oct 5 2026.

- [ ] **9. Ship: `python3 tools/ship.py <ID>`.** The owner runs it after the build, before `promote.py`. It bumps the version when `src/` changed (DF and CH patch, EN minor), moves the ticket's row out of the Inbox or Up next into **Shipped** as `hash pending`, and writes the handoff file with step 11's files and message. It refuses before writing when an input is wrong and restores every file when a check fails after (CH0079, CH0091-TOOL-2611181905). Step 17 fills in the hash and the backlog header after the merge.
- [ ] **10. State report before the commit (AC2, 14 Oct).** `python3 pre_promote.py --quiet` while the change is still uncommitted; fix any FLAG on `dev` now so it rides in this commit (a stale design baseline, prose in a machine-read backlog column, a transient file, a read receipt that is LATE). A receipt FAIL (section 10, RR2) stops the promote outright. `promote.py` runs it and asks.
  **With a handoff file (PR5).** When the apply script left one and the tree still matches it, `promote.py` marks each FLAG expected or UNEXPECTED: all expected passes with no question, any other stops. Only untracked-type findings (sections 4 and 7) can be expected, among them a backup set named with the ticket's tag, which step 20 then clears (CH0091-TOOL-2611181905). `python3 promote.py --no-handoff` ignores the file and asks as above. A section 13 FLAG (Claude Code's permissions) is never expected: `promote.py` prints the changed lines and asks `Reviewed? continue`; y carries on, keeps any handoff for step 11 and records "Permission change reviewed at step 10: <lines>" in the commit body; n stops (CH0003). A receipt that is LATE and holds its written reason (a `LATE because:` line) joins the same question: the reason is shown, and y records "Late read receipt accepted at step 10 (<ticket>): <reason>"; a LATE with no reason stops with a handoff and is asked without one (CH0005). Section 14, Inbox rows untriaged past seven days, is a notice: `promote.py` lists it at step 10 on every promote and never stops on it, with or without a handoff; triage happens at the Monday review (CH0006).
- [ ] **11. Commit — stage by path, never `git add -A`.** `git status --short` first, then `git add <the files you actually changed>`, then `git commit -m "...why, not just what..."`.
  **After the commit (PR4).** `promote.py` reads `git status`: a tracked change or an untracked file that is not ignored stops the run and names the file, so a file left out cannot reach the merge.
  **From the handoff file (PR5).** When the apply script left one and the tree still matches it (same HEAD, same file contents, nothing else changed), `promote.py` shows its files and message and one Enter commits them; `n` types them by hand. Otherwise it says why and asks. After any commit a leftover handoff file is renamed handoff.last.json (CH0003).
  `-A` sweeps in one-shot `apply_*.py` scripts and `.bak` backups, which then need reverting out of a commit that has already been pushed.
  **`-m` takes one line.** A multi-line message fails in zsh (`switch 'm' requires a value`) and, with the steps typed one at a time, the next step runs as if the commit had succeeded. Oct 5 2026: that shipped RD3b with no commit behind it.
  **State the test decision in the commit**, per `tests/RUBRICS.md`:
  a new test, an updated one, or none and why. The rubric has three
  answers and "none" is a valid one — an unstated decision is not.
- [ ] **12. Merge to main.** `git checkout main && git merge dev` (fast-forward expected).
- [ ] **13. Health check, then deploy.** `python3 tools/health_check.py` → `python3 build.py --deploy`, which prints `Environment: PRODUCTION` and refuses a page carrying the staging project, no URL or a secret key (CH0087-OPS-2611180920). Two gates hold the deploy: static checks (check 9 refuses a Supabase URL or key in `src/app.jsx`), and the tree gate, which refuses off `main` or with any uncommitted tracked change. If a gate fails, the deploy is blocked. Fix on dev, don't override.
  **Decided from the repo (PR4).** `promote.py` deploys when `src/` changed on `main` since the production commit on line 4 of `docs/BACKLOG.md`, skips with no health check otherwise, and asks only when that commit cannot be read.
  **Why `health_check` runs on BOTH sides of the deploy.** Step 15 tells you what *landed*; this run tells you what you *started from*. Without it, a FAIL at step 15 cannot distinguish "the deploy broke it" from "it was already broken" — and what you do next differs in those two cases. It also catches a dirty tree or a dev/main mismatch **before** anything reaches a user rather than after.
  **Run 11 to 13 as one chain.** A chain stops at the first failure; steps
  typed one at a time do not. Step 9 has already edited `docs/BACKLOG.md`,
  so include it in the `git add`:

      git add <the files you changed> && git commit -m "<one line: why, and the test decision>" && git checkout main && git merge dev && python3 tools/health_check.py && python3 build.py --deploy

- [ ] **14. Migration on production (ONLY if this ticket touches the DB).** Run the SAME reviewed SQL in the **production** Supabase SQL editor. Confirm the verification SELECTs against real data (e.g. a user's ~69, all live).
  **Decided from the repo (PR4).** `promote.py` lists the files under `supabase/migrations/` changed between origin/main and main. None: it says so, names the newest, and asks nothing. Some: run and verified, written and runs later, or stop; later is not offered when the same promote deploys `src/`, because the migration runs right after the code. A later answer is recorded in docs/.migrations-pending.json, committed at step 17, flagged by `pre_promote.py` on every run and asked about at every promote until confirmed run. With no origin/main the old question comes back.

## After deploying

- [ ] **15. Health check.** `python3 tools/health_check.py` → green (200, Babel pinned, app root, fresh deploy timestamp). `promote.py` skips it when step 13 deployed nothing (PR4).
- [ ] **16. Verify on a user's real data.** On smart-crm.example, confirm the actual change works live for the real user (she edits / soft-deletes / taps a stage / etc.). **The deploy being "up" is not the close — the real user doing the real action is.**
- [ ] **17. Bookkeeping on `main`, before the push (PR3, 12 Oct).** Still on `main`, after step 16: `python3 tools/sync_backlog.py --index --fix`, replace `hash pending` in the Shipped row with the commit that shipped it, and commit the two lines: `Record <ID> as shipped: production at <hash>`. `promote.py` does this itself. The push guard in step 20 refuses until the header names the last `src/` commit on `main`, so this cannot wait until after the push, as it did before BK1. The same commit files the apply script's follow-ups in the Inbox with fresh IDs, from the handoff the promote retired at step 11, used or not, when its ticket is one being recorded; a rerun adds no duplicate (CH0006).
- [ ] **18. Design baseline ratchet (AC3, 14 Oct).** On a `src/` promote, still on `main`: `python3 tools/check_design_system.py --write-baseline`; if every count is at or below the recorded one and any fell, commit `docs/.design-baseline.json` as `Record design baseline: ...`; a count that rose restores the old file and stops. `promote.py` does this itself. The gate only tightens here, never loosens.
- [ ] **19. Return to safe state.** `git checkout dev` → `git merge --ff-only main` (dev takes the step 17 commit). Nothing else to restore: the build chose the database (CH0087-OPS-2611180920).
- [ ] **20. Back up off-machine.** `git push origin dev` → `git push origin main`.
  The push is refused when line 4 of `docs/BACKLOG.md` does not name the last `src/` commit
  on `main` (`python3 tools/sync_backlog.py --index`); the message prints the fix, `python3 tools/sync_backlog.py --index --fix`, which step 17 runs on every promote.
  After the push, `tools/clean_backups` deletes the apply-script backups whose
  originals are now on `main` (CB1). `promote.py` runs it; by hand it is a
  line of its own, never appended to a chain.
  Then `promote.py` clears `~/smart-crm-scratch`, where dry runs, flake measurements and phased E2E state go, unless it is a symlink or holds the repo, and says which (CH0104).
  **Run 19 and 20 as one chain:**

      git checkout dev && git merge --ff-only main && git push origin dev && git push origin main && python3 pre_promote.py --quiet


## After the promote

- [ ] **21. Coach, after (AC5, 14 Oct).** On a ticket that changed `src/`, Claude runs `/ai-coach after <ticket>` now: a fresh reviewer that did not see the build, then the retrospective. Its note is folded into the single Open Brain entry of step 22. Docs-only and tooling tickets skip this unless the owner asks.
- [ ] **22. Record to Open Brain — AFTER step 16, never before.** One combined entry: the ship note and, on a `src/` ticket, the coaching note from step 21. Claude shows the full text; the owner's "write it" captures it and is always the last word: nothing runs after it. Ship notes, decisions, anything learned. **The timing is the rule, not a preference.** `docs/BACKLOG.md` lives in the repo, so the Shipped row of step 9 becomes true at the same instant the code does — they move in the same commit. Open Brain sits *outside* the repo and does not move with the promote, so an entry written early can be left asserting something that never shipped. `capture_thought` is **append-only** — no edit, no delete — so a premature entry can only be contradicted, never corrected. Added Sep 30 after exactly that happened; it came true, and the exposure was still real. Open work in the entry is named by its backlog ID only, including the Inbox IDs `promote.py` prints after step 17 (CH0006).

## If anything's wrong

- [ ] Roll back from the last good `main` commit:
  `git checkout main && git reset --hard HEAD~1 && python3 build.py --deploy`
  (then investigate on dev). Code rolls back in seconds — this is *why* the DB stays out of the automated pipeline.

---

**Golden rule:** never skip step 6. Every production crash so far has been a
render error that only shows when you actually open a screen. The build
compiling clean is necessary but NOT sufficient — Babel catches syntax, not
"this prop was never passed."
