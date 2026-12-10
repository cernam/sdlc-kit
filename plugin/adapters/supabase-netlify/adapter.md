# Supabase + Netlify SPA adapter

The stack this adapter serves: a single-page app built by `build.py`, data in Supabase (staging and production projects), hosting on Netlify. Turned on by `sdlc.toml` `[project] adapter = "supabase-netlify"`.

What the adapter carries: static checks 4, 5, 8 and 9 (`checks.py`), the staging-guard check, the health check, `run_tests.py`'s staging cleanup, and the `build.py` a new project starts from (in the kit's Copier template).

Copied from the first project's SDLC.md and tests/RUBRICS.md Part 2 at 2f6513e (CH0108 step 9); the project's own values are in its `sdlc.toml`.

## Environments

| Environment | URL | Database | Purpose |
|-------------|-----|----------|---------|
| **Production** | the production site (`[deploy] production_url`) | Supabase PROD (`[supabase] prod_ref`) | What the real user uses |
| **Staging** | Netlify draft URL | Supabase STAGING (`[supabase] staging_ref`) | Test before live |
| **Local** | `dist/index.html` in browser | Supabase STAGING (a plain `build.py`) | Quick visual sanity |

Production and staging use **separate Supabase projects** so test data never
touches real customer data. The app source (`[checks] source_file`) names neither: `build.py` writes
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


## Code guardrails (the crash classes that actually bit us)

- **Temporal dead zone (TDZ):** a `const` referencing another `const` before
  its declaration line crashes the app at load. Place dependent maps after
  their referenced declarations. `static_checks.py` / ESLint watch for this.
- **Single source of truth for status:** labels + definitions + colors live on
  the app's status constant. Never hardcode a label string — read it from that constant.
- **Soft-delete chokepoint:** `dbLoadAccounts` filters `deleted_at IS NULL`
  once, so every consumer inherits the exclusion. Don't patch per-read-path.
- **Pinned CDN deps** in `build.py` (Babel 7.24.7, React 18.3.1, etc.) — an
  unpinned Babel once blanked the whole app. `health_check.py` watches for it.
- **`python3`, not `python`** on this Mac.
- **Never skip the click-through** (open a record) — every production crash so
  far only showed when a screen actually rendered.

# Security: the stack's surfaces (RUBRICS.md Part 2)

The permissions section, the same for every project, stays in RUBRICS.md.

## The core question

For any change, ask: **"Does this touch a security surface?"**

The surfaces, concretely:

1. **RLS / database policies** — new table, new column holding user data, or any
   change to a policy.
2. **Auth** — login, signup, session handling, the `is_admin` or `ai_enabled`
   flags, anything that decides *who can do what*.
3. **The serverless functions** (`netlify/functions/`) — these run with the
   service role key and **bypass RLS**. Their own logic is the boundary.
4. **Anything the client can send** that the server or database acts on —
   new fields written to the `activities` or `account_contacts` tables (or
   their `extra` JSONB), a new request shape, a new proxy `type`.
5. **Secrets** — keys, env vars, anything that could end up in source or history.
6. **Claude Code's permissions** — `.claude/settings.json` (`allow`, `ask`,
   `deny`, and the hooks it runs) and the code of any allow-listed tool that
   writes or deletes files, whose own refusals are then the boundary.
   `pre_promote.py` section 13 flags a change to either.

- **No** → proceed. No security step. Most tickets land here.
- **Yes** → work the matching section below before promoting.

---

## Why RLS is the thing

The publishable key is in the page source **by design**. That is not a leak — but
it means anyone on the internet holds a valid API key to the Supabase project.
The *only* thing between a stranger and the data is whether Row Level Security
is correct.

Verified correct in production (Aug 2026):

| table | RLS | policies |
|---|---|---|
| `accounts` | on | SELECT/INSERT/UPDATE/DELETE, all `auth.uid() = user_id`, `with_check` on both writes |
| `profiles` | on | SELECT only, `auth.uid() = id` — clients cannot write, so no self-promotion to `is_admin` |
| `app_settings` | on | SELECT for any authenticated user — correct; it holds one row of app-wide config |

**The `with_check` detail matters.** A policy that filters reads but has no
`with_check` on writes lets a user insert or update rows attributed to *someone
else*. Both write policies on `accounts` carry it. Any new policy must too.

---

## If the change touches RLS or adds a table

- RLS **enabled** on the new table (a table without it is world-readable to
  anyone with the publishable key).
- A policy for **every** operation the app performs on it.
- Every policy scoped to `auth.uid()`. No policy whose condition is `true`
  unless the data is genuinely app-wide, non-sensitive config.
- `with_check` on every INSERT and UPDATE policy.
- Verify with the audit queries below **after** the migration, on the real
  project — not from the migration file, which only says what you intended.

## If the change touches a serverless function

These run with `SUPABASE_SERVICE_ROLE_KEY` and bypass RLS entirely. The existing
`ai.js` is the reference implementation — match its shape:

- Reject wrong HTTP methods.
- Validate inputs against a **whitelist**, not a blocklist (`MAX_TOKENS[type]`
  is the pattern — an unknown `type` is rejected before anything else happens).
- Require the `Authorization: Bearer` header and verify it with
  `sb.auth.getUser(token)`. **No endpoint gets to skip this.**
- Check the caller's authorization (`ai_enabled`, or whatever gates the feature)
  after identity, before doing work.
- Secrets from `process.env` only.
- **Never return upstream error bodies to the client** — return a status and a
  generic message. `ai.js` does this deliberately.
- A function that writes `accounts`, `activities` or `account_contacts` sends
  `expected_version` (and `last_op`) as the client does: the service role
  bypasses RLS, not the version check, which applies to every role but the
  table owner and since 0014 refuses a write without a version (`PT428`)
  (EN0043).

The realistic failure mode here is not writing a bad endpoint from scratch — it's
copying the shape of `ai.js` for a new one and dropping a check. **R4 adds a
`followup_detect` type and is the next ticket that lands in this section.**

## If the change adds client-writable data

Client-side validation is a UX feature, not a security control — a crafted
request goes straight past it. Today the `activities` and `account_contacts`
tables hold their known fields as columns, but each row's `extra` JSONB has
no server-side shape validation, which means a user can corrupt **their
own** data. That's a bounded, self-inflicted problem, not a breach, which is
why it's on the backlog rather than blocking.

- Note the exposure in the ticket rather than silently assuming client checks
  hold.
- Never let client input decide *authorization* (which rows, which user, which
  feature) — only *content*.

## If the change touches secrets

- Never commit a key. `env.local.json` is gitignored and has never been tracked
  — keep it that way.
- Removing a key from the working tree does **not** remove it from history. If
  one is ever committed, rotate it; don't just delete the line.
- Supabase URLs and keys live in `env.local.json`, never in `src/`: `build.py`
  writes them into the page, and static check 9 blocks one in the source.

## What already functions as security infrastructure

Worth naming, because it wasn't built under this label but does the work:

- **`static_checks.py`** — runs on every push via the pre-push hook.
- **Pre-commit hook** — blocks a commit carrying a staging Supabase URL when
  promoting to production. This has fired correctly and been heeded.
- **`health_check.py`** — verifies deployed state, CDN pins, and credentials in
  source.
- **CDN version pinning** — Babel, React, supabase-js are pinned rather than
  floating on `@latest`, so an upstream compromise can't silently ship.
- **E2E suite** — mutating tests are staging-only; production runs read-only
  smoke. That separation is a safety control as much as a testing one.

---

## Audit queries (run against production, read-only)

Coverage — every public table, RLS state, policy count:

```sql
select c.relname as table_name, c.relrowsecurity as rls_enabled,
       count(p.polname) as policy_count
from pg_class c
join pg_namespace n on n.oid = c.relnamespace
left join pg_policy p on p.polrelid = c.oid
where n.nspname = 'public' and c.relkind = 'r'
group by c.relname, c.relrowsecurity
order by c.relname;
```

Contents — what each policy actually enforces:

```sql
select tablename, policyname, cmd, qual, with_check
from pg_policies where schemaname = 'public'
order by tablename, cmd;
```

Secrets in the working tree:

```
grep -rnE 'service_role|eyJ[A-Za-z0-9_-]{20,}|sk-ant-|sk-[A-Za-z0-9]{20,}' \
  --include='*.js' --include='*.jsx' --include='*.json' --include='*.toml' \
  --include='*.md' --include='*.sql' . | grep -v node_modules | grep -v '^./dist/'
```

Expect only: `grant ... to service_role` lines in migrations (those are SQL
grants, not keys) and publishable keys, which are public by design.

Run the full set when a change lands in a "yes" category, or periodically —
quarterly is plenty at current scale.

---

## Proportionality — the honest scope

This is a two-user app maintained by one person, holding one household's
business contact data: facility names, staff names, business phone numbers,
sales notes. That is ordinary business data, **not** regulated health data.
Importing SOC 2 or HIPAA machinery would be waste.

The standard that fits today: *could a competent stranger get in, or run up the
bill?* As of the August 2026 review, no — RLS is correct, the one server-side
endpoint authenticates properly, no secrets are in source or history, and the
legacy JWT keys (including the orphaned `service_role`) are disabled.

**Known and accepted at current scale:**

- No rate limiting on the AI proxy — an authenticated user could loop requests
  and run up the Anthropic bill.
- No server-side JSONB validation — a user can corrupt their own data.
- No MFA on the two real accounts.
- No audit logging of who changed what.

**These change from "accepted" to "required" the moment a third party's data
lands in this app** — a pilot user, a customer, anyone who isn't the owner or
the real user. That's the trigger to revisit, and it's the same trigger the
customer-discovery work is circling. If the app becomes a product, this
section gets rewritten before the first outside user signs in.

---

## The workflow contract

When a change is worked on **with Claude (chat)**: Claude applies this rubric,
states the security decision with reasoning ("touches the proxy function — here's
the checklist" / "UI only, no security surface"), the same way it states the test
decision. The owner can overrule.

When a change is made **without a Claude chat**: same rubric — see `CLAUDE.md`
so Claude Code makes the same call at build time.

---

