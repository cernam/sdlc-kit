# Smart CRM — Development Process (SDLC)
<!-- governance: layer=2 role=POLICY enforcer=pending -->

A right-sized process for a solo developer maintaining a live product.
Heavy enough to prevent the bugs and chaos that hurt a real user (a user);
light enough that one person actually follows it every time.

**Guiding principle:** A light process you follow every time protects more
than a heavy process you abandon under deadline pressure.

The detailed pre-deploy steps live in `DEPLOY_CHECKLIST.md`. This file is the
*why* and the shape; the checklist is the *do*.

> **Layer 2 — POLICY.** What is true about this project: its environments,
> its branches, its three safety zones, and who may act without a human. It
> deliberately does **not** enumerate the deploy sequence —
> `DEPLOY_CHECKLIST.md` is the single gate authority, and a second enumeration
> of its steps is how the two drift apart. Which document answers which
> question is listed under *Documents and their roles* below.

---

## Three safety zones

Every change is protected by how it's handled:

- **Code** → automated gates. `static_checks.py` (and `smoke_test.py` once
  wired) hard-block a production deploy on failure. You cannot ship code that
  fails a gate.
- **Database** → always manual and reviewed. Migrations and data-health checks
  are never automated, never auto-run. A human writes the SQL, reviews it, and
  runs it in the Supabase SQL editor — staging first, then production.
- **Credentials** → the build. `build.py` writes the target environment's
  Supabase values into the page and refuses the other environment's, and
  static check 9 blocks one in `src/app.jsx` (CH0087-OPS-2611180920). There is
  nothing to switch and nothing to grep (CH0088-OPS-2611180922).

Why the database stays out of the automated pipeline: a bad code deploy rolls
back from `main` in seconds; a bad migration against a user's real data does
not. Keep the human hand on the DB.

---

## Who acts

Three zones, written as permission rules in `.claude/settings.json`. The zones
say who acts; `DEPLOY_CHECKLIST.md` says what the steps are.

### Build zone — Claude Code acts without asking

On `dev`, against staging: the build, `static_checks`, the draft deploy and the
E2E suite, the health check, the read-only git commands, and, through the
handoff skill and the reviewer agent, the review and the staging handoff. The
permission file allows these commands without a prompt. An edit under `src/` or
`tests/` still asks today, because no allow rule covers it; removing that prompt
is its own change, made after the read receipt has been used on real tickets.
**Then Claude stops at the green staging draft.**

### Guardrail zone — Claude Code asks first

Edits to `tools/`, `build.py`, `run_tests.py`, `pre_promote.py`, `githooks/`,
`.claude/`, `netlify.toml`, the governing documents and the two baseline files.
An agent's cheapest route past a failing gate is to edit the gate, so these are
never unattended: Claude writes an apply script and you run it.

### Promote zone — the owner only

The commit, the merge, the
production deploy, step 16 against a user's real data, every migration, and the
Open Brain entry at step 22. These are denied outright to Claude Code. The
Database zone above is not negotiable: never automated, never auto-run, no
exceptions for a small migration.

**Where this is enforced.** For Claude Code, the zones above are written as
permission rules in `.claude/settings.json`: the promote steps are denied
outright, and an edit to a gate file or a governing document stops and asks.
The rules match a command as it is typed, so they are a guardrail and not a
sandbox; a script that itself runs git is not caught.

### The cap is fixed, not judged

**One boundary applies to every change: green staging draft, then stop.** It is
not Claude's assessment of a particular change's risk.

There are no risk tiers. A tier table was once specified, with wider ceilings
for changes judged low-risk, and it was never built: it needs a mechanical
classifier, and an agent asked to grade its own change, while motivated to
finish, finds the change low-risk. So the narrowest ceiling applies to
everything. The old specification is kept at
`docs/archive/AGENTIC-SDLC-SPEC.md` for its history.

### An autonomous run leaves evidence, not a summary

Every step Claude claims to have run appears with its **actual output** — the
`static_checks` result, the draft URL, the test count, the rendered PNG. A step
reported without its output did not happen, and should be treated as not having
happened.

**This is the weak point, and it is worth naming rather than glossing.** Nothing
binds a gate result to the diff it checked, so the evidence is produced by
the same party making the claim. Read the outputs, not the claims. That is also
why the cap sits where it does: everything past the draft is yours.

### Moving a step between zones

A step moves toward Claude only by a change to `.claude/settings.json`, made by
an apply script you run and recorded here, after the evidence shows it is safe.
It never moves because Claude judged it safe.

Moves so far:

- Oct 7, RR1: `Bash(python3 tools/check_receipt.py *)` is allowed. The tool
  only reads the diff and the receipt and writes nothing.

### Two limits that hold everywhere

- **Never report a step that was not run.** A gate result is its output, shown.
- **The file bridge is not the Mac.** Claude's shell on the bridge is a Linux
  machine with the folder mounted, with no Netlify CLI and no Babel, so a
  build, a static check or a draft deploy run there proves nothing about the
  Mac. Claude Code in Terminal runs on the Mac and may run them; the production
  deploy is the owner's in either case.

---

## Documents and their roles

Only `DEPLOY_CHECKLIST.md` may define a gate, add a step or reorder the
sequence. Every other document describes, and none of them overrides a step.
Two documents once both claimed that authority and drifted apart; this rule is
what stops it happening again.

| Document | The question it answers |
|---|---|
| `README.md` | What this is and how to run it |
| `CLAUDE.md` | What an agent may do, and how a change is planned, built and proven |
| `SDLC.md` | Environments, branches, safety zones, and who may act |
| `DEPLOY_CHECKLIST.md` | Exactly what to do to ship |
| `docs/BACKLOG.md` | What the work is and what has shipped |
| `docs/DESIGN-SYSTEM.md` | What the interface must look like |
| `tests/RUBRICS.md` | When a change needs a test, a security review or an accessibility check |

Each of these carries a marker comment on its second line. The marker is a
label that `tools/check_governance.py` reads; nothing else depends on its
numbers. Evidence and retired documents live in `docs/archive/` and are not
checked.

**What the governance check reports.** Four things, and none of them can block
a deploy: every document a governed document names exists; every tool or
config path it names exists; each single-answer fact registered in `CLAUDE.md`
is stated by its owner and contradicted nowhere; every governed document
carries its marker.

---

## Environments

| Environment | URL | Database | Purpose |
|-------------|-----|----------|---------|
| **Production** | https://smart-crm.example | Supabase PROD (`prod...`) | What a user uses |
| **Staging** | Netlify draft URL | Supabase STAGING (`stag...`) | Test before live |
| **Local** | `dist/index.html` in browser | Supabase STAGING (a plain `build.py`) | Quick visual sanity |

Production and staging use **separate Supabase projects** so test data never
touches real customer data. `src/app.jsx` names neither: `build.py` writes
the URL and key into the page for the environment it builds (CH0087-OPS-2611180920). A plain
build and `--deploy-draft` get staging, `--deploy` gets production, and no flag
chooses otherwise. The build refuses a page carrying the other environment's
project, no URL, or a secret key, and after a draft deploy it checks the
served page the same way.

### The local secrets file

`build.py` reads both sets from **`env.local.json`** in the repo root, and
`run_tests.py` reads staging's for its cleanup. That file is gitignored and
never leaves this machine, which is why keys are never hand-typed and never
committed. If it is missing, `build.py` refuses and points here. Its shape:

```json
{
  "production": {
    "url": "https://<prod-project-ref>.supabase.co",
    "anon_key": "<production publishable key>"
  },
  "staging": {
    "url": "https://<staging-project-ref>.supabase.co",
    "anon_key": "<staging publishable key>"
  }
}
```

Before anything else, confirm it is ignored: `git check-ignore env.local.json`
must print the filename. Both Supabase projects already exist — this file only
records how to reach them. Rebuilding staging itself is ENV1's job
(`docs/tickets/TICKET-ENV1-staging-refresh.md`), which also sets out why staging
is a sound rehearsal for app changes and a poor one for data changes.

---

## Branch model

Two branches.

- **`main`** — always reflects what's deployed to production. Never broken.
  Your known-good rollback point.
- **`dev`** — where you work. Can be messy.

You only merge `dev` → `main` after the change passes the deploy checklist.
Claude Code builds on `dev`. The production promote (commit, merge,
deploy, migration runs) stays in your hands — the human-held gate.

---

## The development loop

**The sequence lives in exactly one place: `DEPLOY_CHECKLIST.md`.** It is
the only gate authority. This section describes the *shape* and
sends you there for the steps.

A ten-step summary of that sequence used to sit here, and it is instructive
that it was removed rather than updated. It was accurate when written and
silently wrong a week later: it showed the health check running once, after
HK2 (`1c4b302`) made it run on both sides of the deploy, and it had no step for
Open Brain timing, now step 22. Two descriptions of one sequence diverge, and
the policy file gets no exemption from that.

**The shape.** Work happens on `dev` against the staging database. Nothing
reaches production before it has been seen working on a real Netlify draft —
not on localhost, not in a code review. The promote is a short, ordered,
human-held sequence: commit, merge, deploy, then
verification against a user's real data. Returning to a safe state — `dev`,
level with `main` — is the last step of the loop, not cleanup after it.

**What varies.** Migrations and data-health checks apply only when the ticket
touches the database; display-only and code-only tickets skip them. That is the
one conditional branch in the whole process, and the checklist marks every step
it governs.

---

## Migrations (only when a ticket touches the DB)

1. Claude Code **writes** the migration as a reviewable `.sql` file. It does
   **not** run it.
2. You and Claude review it together — idempotent (`ADD COLUMN IF NOT EXISTS`),
   non-destructive, with self-verifying `SELECT`s at the end.
3. You run it **manually** in the Supabase SQL editor: **staging first**,
   verify, then **production** at promote.
4. Deploy code first; run the migration promptly after (the app tolerates the
   column being briefly absent).

Never auto-run. No `pg_cron`. No migrations wired into `build.py`.

---

## Record-keeping

- **Open Brain** is the decision + history record — ship notes, design
  decisions, tickets, learnings. This replaced GitHub Issues.
- **`docs/BACKLOG.md` is the shipped record** — one row per ticket with the
  commit that shipped it, checked against git by `tools/sync_backlog.py` on
  every build. Together with `git log`, which carries the *why*, that is the
  changelog. A hand-maintained changelog file stood here until Sep 30 and was
  retired: it had stopped in June while thirty-three tickets shipped, and this
  line claimed it was generated from `git log` when nothing generated it. The
  replacement verifies itself, which the old one never did.
- **Git commit messages** say *why*, not just *what*.
- **Version string** in `src/app.jsx` (About section) and the `build.py`
  header comment on a release: patch (bug fix) / minor (feature) / major
  (migration or breaking change).

---

## When to add MORE rigor

Add the next layer only when the trigger happens:

| Trigger | Add |
|---------|-----|
| First paying customer | `smoke_test.py` hard-gates every deploy (no manual skip) |
| Second developer joins | Mandatory PR review before merge to main |
| First enterprise/regulated-industry prospect | Formal requirements, audit log, compliance gates (ProjectB rigor) |
| Multiple reps depend on uptime | Monitoring/alerting, incident response, status page |
| Sensitive PII at scale | Security review, pen test, SOC 2 path |

Don't add these preemptively. Each solves a problem you don't have yet.

---

## What we deliberately DON'T do (yet)

Because they solve multi-person coordination problems a solo developer doesn't
have:

- Formal requirements sign-off (you're the stakeholder)
- Change control board (you're the only one changing things)
- Sprint ceremony / story points / velocity (no team)
- Mandatory peer review (no peer — but self-review the diff at step 10)
- Platform-divergent UI / responsive-shell rebuilds (dropped as gold-plating —
  keep the app consistent across devices unless a real problem appears)

These re-enter when you bring on help or chase regulated enterprise customers.
The ProjectB heavy process isn't wrong — it's aimed at a different scale, and
becomes a sales asset for enterprise regulated-industry later.

---

## Code guardrails (the crash classes that actually bit us)

- **Temporal dead zone (TDZ):** a `const` referencing another `const` before
  its declaration line crashes the app at load. Place dependent maps after
  their referenced declarations. `static_checks.py` / ESLint watch for this.
- **Single source of truth for status:** labels + definitions + colors live on
  the `STATUSES` constant. Never hardcode a label string — read from `STATUSES`.
- **Soft-delete chokepoint:** `dbLoadAccounts` filters `deleted_at IS NULL`
  once, so every consumer inherits the exclusion. Don't patch per-read-path.
- **Pinned CDN deps** in `build.py` (Babel 7.24.7, React 18.3.1, etc.) — an
  unpinned Babel once blanked the whole app. `health_check.py` watches for it.
- **`python3`, not `python`** on this Mac.
- **Never skip the click-through** (open a record) — every production crash so
  far only showed when a screen actually rendered.
