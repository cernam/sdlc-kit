# Smart CRM — Rubrics: testing, security, accessibility
<!-- governance: layer=5 role=STANDARD enforcer=rubric -->

Three rubrics in one file, one part each. Each asks one question of a change
at design time and says what to do when the answer is yes:

- **Part 1, Testing** — would it matter if this silently broke?
- **Part 2, Security** — does it touch a security surface?
- **Part 3, Accessibility** — does it add a control, an input, a modal or a
  colour pair? This part also holds the verified contrast table.

Until Oct 2 2026 these were three separate files. The text of each part is
unchanged.

---

# Part 1 — Testing

The E2E suite in `tests/e2e/` is only as valuable as it is current. The habit
that keeps it trustworthy: **add or update a test whenever you change a behavior
you'd care about regressing** — not chasing coverage for its own sake, just
pinning the things that would be bad if they silently broke.

This file is the shared rubric so the decision is consistent, whether the change
comes through a Claude chat, Claude Code, or a hand edit.

---

## The core question

For any change, ask: **"If this behavior silently broke in three months, would
that be bad?"**

- **Yes** → it warrants a test (new or updated).
- **No** → it doesn't. Don't add one just to add one.

---

## Warrants a test (new)

- **Validation / business logic** — e.g. contact rules (record-0 name required,
  blank-row blocking, email format), tier logic, status transitions.
- **Data-write paths** — any save / delete / status change / hold / resume, i.e.
  anything that touches the database. These are the highest-value tests.
- **Bug fixes** — the bug itself becomes a regression test so it can never come
  back. (The empty-contacts crash is the canonical example: it slipped past
  manual testing once; now it's permanently guarded.)
- **User-facing flows** — a sequence that would be visibly broken if it
  regressed (login, add account, navigate, edit + save).

## Update an existing test (not a new one)

- You changed **how a covered behavior works** — the test asserting the old
  behavior must change with it, or it fails correctly-but-annoyingly.
- You renamed/moved UI that a selector targets — update the selector.

## Does NOT need a test

- Pure styling / CSS with no behavior change.
- Copy / text changes (unless the exact text is the thing under test, e.g. a
  validation message a test asserts on).
- A **refactor already covered by existing tests** — the existing suite IS the
  safety net (this is exactly why P1 needed no new test: the point was that the
  existing tests proved behavior was preserved).
- Throwaway / exploratory work.

## Deliberately DON'T over-test

An over-stuffed suite of brittle, low-value tests is its own failure mode: it
gets slow, breaks for trivial reasons, and trains you to ignore red — which
defeats the purpose. **Quality of coverage over quantity.** When the honest
answer is "not worth a test," that's a valid answer.

---

## Test data & safety rules (non-negotiable)

- **Mutating tests run on STAGING ONLY**, against the worker's own test user
  (`admin-test*@example.com`, one per Playwright worker, listed in
  `TEST_USER_EMAILS` in `tests/.env`; TP2). A new worker user is created in
  Authentication, Users, then seeded with `tests/seed_worker_users.sql` (TP4),
  then added to the list. Never against a user's production book.
- **Production runs read-only smoke only** (`@smoke-readonly` tag). The
  `run_tests.py production` wrapper enforces this — it refuses to run mutating
  specs against prod.
- Test-created accounts use the `ZZZ E2E` name prefix so they're easy to spot.
- **Staging runs 4 workers in parallel** (`run_tests.py`, about 2 minutes; serial
  was about 6). That depends on a setting outside git: Supabase staging, Authentication, Rate limits, 'Rate limit for token refreshes' = 1000 per 5 min per IP (was 150).
  If sign-ins start failing with 429s, check that value first. Production is
  always 1 worker.

---

## How to add a test (quick reference)

1. Decide: new test, or update existing? (rubric above)
2. Put it in the right spec:
   - `e2e/accounts.add.spec.js` — add/edit account + contact validation (mutating)
   - `e2e/smoke.readonly.spec.js` — read-only, prod-safe smoke
   - new `*.spec.js` for a genuinely new area
3. Use stable selectors (this app has no `data-testid`; use role / text /
   placeholder). Reliable anchors already known:
   - login: email placeholder `you@example.com`, password placeholder
     `Password`, `Sign in` button; post-login signal = top-bar **Add account**
     button — present on every view, but NOT always inside the viewport:
     RD11 measured it at x=418 on a 375px viewport. Use it as a presence
     signal only, never as evidence a control is reachable.
   - bottom nav: `nav.bottomnav` with 3 `button.tab` (Home/Accounts/Reports).
   - accounts list: `<h1>Accounts</h1>` + search placeholder
     `Search name, city, contact…`.
   - contact rows: `.contact-edit-row`; add-modal heading `Add account`; submit
     button `Add` (exact) / `Save` (edit).
4. Run it green against **current** (correct) behavior first — that's the
   baseline. Only then rely on it to catch regressions.
5. Run the whole suite before promoting: `python3 run_tests.py staging <url>`.

---

## The workflow contract

When a change is worked on **with Claude (chat)**: Claude applies this rubric,
states the test decision with reasoning ("needs a test — here's the draft" /
"covered by existing suite" / "no test needed because …"), and drafts the test
when warranted. The owner can overrule (he knows things the rubric doesn't).

When a change is made **without a Claude chat** (Claude Code, hand edit): the
same rubric applies — see `.claude/` guidance and the CLAUDE.md note so that
Claude Code is prompted to make the same call at build time.

---

# Part 2 — Security
<!-- sdlc-kit: the stack's security checks (database rules, functions, secrets, audit queries) are in the adapter's adapter.md; the permissions section is the same for every project (CH0108 step 7). -->

## If the change touches Claude Code's permissions

Added Oct 23 (RS1), after RB1 allow-listed a tool that writes tracked files and
had no surface to name. A permission is what Claude Code may do without asking;
changing one moves the line between "Claude does it" and "the owner decides".

- Show the `allow` / `ask` / `deny` diff in the handoff. `deny` and `ask` never
  shrink unless the ticket says so and why. A hooks change counts too: a hook
  runs a command in every session.
- An allow-listed tool that writes or deletes files is bounded only by its own
  refusals. Each refusal gets a test, a mutation proves the test catches its
  removal, and the tool's command passes the CB1 truncation test: no cut of it
  can touch a tracked file.
- A tool that writes tracked files puts back only what git already holds
  (RB1's HEAD rule), or the ticket says why not.
- Every run is visible to the owner: a log, and a `pre_promote.py` section that
  lists the runs since the last promote.
- The write-capable tools are recorded once, in `WRITE_CAPABLE` in
  `pre_promote.py`. Adding one is a one-line change there; section 13 then
  watches its code whenever an `allow` entry names it.

The worked example is `tools/restore_backup` (RB1).

---

---

# Part 3 — Accessibility

Two things in one file: **what the August 2026 audit found and fixed** (so the
baseline is recorded rather than re-derived), and **the habit** that keeps it
from drifting — the same shape as the testing and security parts above.

The standard is **WCAG 2.1 Level AA**. That's what ADA web claims are typically
measured against in the US; there is no separate "ADA technical standard" for
private-sector web apps.

---

## The core question

For any change, ask: **"Can someone use this without a mouse, and read it
without perfect eyes?"**

Two sub-questions cover most of it:

1. **Is every interactive thing reachable and visible by keyboard?** Tab to it,
   see where you are, activate with Enter or Space.
2. **Does every control say what it is?** Icon-only buttons need an
   `aria-label`; inputs need a label or `aria-label`.

- **No new interactive element, no new color, no new text size** → nothing to do.
  Most changes land here.
- **New button, input, modal, icon-only control, or color pair** → work the
  checklist below.

---

## Audit method

Two passes:

1. **Static analysis of `styles.css`** — palette contrast ratios computed
   directly, focus styles, type sizes, tap targets.
2. **Lighthouse (Chrome DevTools), Snapshot mode, authenticated** — the login
   screen, the dashboard, and the accounts list.

The second pass mattered. It caught two things invisible from the stylesheet:
the failing pill color (defined in a JS constant, not CSS) and the viewport meta
tag (generated by `build.py`). **Reasoning from CSS alone is not sufficient** —
run the tool.

Note: PageSpeed Insights runs remotely and unauthenticated, so it only ever sees
the login screen. Use DevTools Lighthouse in **Snapshot** mode for authenticated
views — Navigation mode reloads and drops you back to login.

---

## Checklist for new work

**New interactive element**
- Is it a real `<button>` or `<a>`? (A clickable `<div>` is not keyboard
  reachable.) The codebase already does this correctly — keep it that way.
- Does it have a visible label, or an `aria-label` if icon-only?
- Does the global `:focus-visible` ring show on it? If the component sets
  `outline: none`, it needs its own replacement.

**New form input**
- A `<label>` or `aria-label`. Placeholder text is **not** a label — it
  disappears on typing and is often skipped by screen readers.
- Font-size at least 16px, or iOS will zoom on focus.
- Errors described in text, not conveyed by color alone (WCAG 1.4.1).

**New color pair**
- Run the contrast check below before committing. 4.5:1 for normal text,
  3:1 for large text (18pt+/14pt bold) and for UI component boundaries.
- Colors defined in `app.jsx` constants (like `STATUSES`) count — a CSS-only
  review will miss them.

**New modal or overlay**
- Focus moves into it on open, is trapped while open, returns to the trigger on
  close. Escape closes it.

**Never**
- Convey meaning by color alone — pair it with text, shape, or an icon. The
  status pills already do this correctly (label + color, not color alone).
- Remove a focus outline without providing a replacement.
- Add `user-scalable=no` or `maximum-scale` to the viewport. It was there once;
  it fails WCAG 1.4.4. Size the inputs instead.

---

## The workflow contract

When a change is worked on **with Claude (chat)**: Claude applies this rubric
alongside the test and security decisions, and states it when there's something
to state — a new control, input, modal, or color pair. Most changes need no
mention. The owner can overrule.

When a change is made **without a Claude chat**: same rubric — see `CLAUDE.md`.
