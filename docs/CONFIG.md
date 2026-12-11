# sdlc.toml

Each project has one `sdlc.toml` at its root. A command (`deploy.*_cmd`, `tests.run_cmd`) is written as you would type it; one that starts with `python3` runs on the interpreter running the engine. Copier writes the first one from the answers to its questions; after that the file is the project's, and comments are welcome. The engine reads it through `plugin/engine/kitconfig.py`.

The engine stops, naming the key, when a required key is missing, a value has the wrong type, or a key is not in this list (so a typo cannot pass silently). `tests/test_kitconfig.py` fails if this list and `kitconfig.SCHEMA` disagree.

## Keys

| Key | Type | Required | Default | Meaning |
|---|---|---|---|---|
| `project.name` | text | yes | | the project's display name, as it appears in its version line |
| `project.repo_folder` | text | yes | | the project's folder name, as cloned |
| `project.workspace` | text | no | `~/Workspace/<repo_folder>` | where the project lives on the owner's Mac |
| `project.scratch` | text | no | `~/<repo_folder>-scratch` | the one scratch folder for dry runs, cleared each loop |
| `project.commands` | table | no | empty: every command through the kit's runner | how the project types a kit command, `name = "command"` (`ship = "python3 tools/ship.py"`); messages that tell you to run a kit command print it. A name left out prints `.sdlc-kit/plugin/bin/sdlc <name>` |
| `version.file` | text | yes | | the file that holds the release line, relative to the project root |
| `version.release_line` | text (regex) | yes | | matches the release line in `version.file` (ship.py bumps it) |
| `deploy.fingerprint_dirs` | list | no | `["src"]` | folders whose content fingerprints a draft build (promote step 6) |
| `receipt.scope` | list | no | `["src", "tests"]` | folders whose diff a read receipt must cover |
| `governance.allow_absent` | table | no | empty | paths documents may cite that correctly do not exist: `"path" = "reason"` |
| `project.adapter` | text | no | empty (none) | the stack adapter, a folder in `plugin/adapters/` (`supabase-netlify`) |
| `checks.source_file` | text | no | `version.file` | the file the static checks read |
| `checks.order` | list | no | adapter, then project, then kit checks | every static check by name, in the order it runs; a name no source provides, or a check left out, stops the run |
| `checks.project` | list of tables | no | none | the project's own check files, each `[[checks.project]] file = "tools/x.py"` defining `CHECKS = {name: function}` |
| `version.prefix` | text | no | `<project.name> v` | the text before `X.Y.Z` in the release line |
| `version.also_in` | list | no | none | other files carrying the same version string, bumped together (Smart CRM: `build.py`) |
| `version.bump_dirs` | list | no | `deploy.fingerprint_dirs` | folders whose change bumps the version at ship |
| `backlog.file` | text | no | `docs/BACKLOG.md` | the backlog file, until P2 moves the backlog to GitHub Issues |
| `backlog.tool` | text | no | empty (no backlog checks) | the project's backlog script, which ship, promote and pre_promote run and read |
| `backlog.shipped_anchor` | text | no | empty | the text ending the Shipped table; it must hold a blank line, where ship.py adds rows |
| `tests.dir` | text | no | `tests` | the E2E suite's folder; Playwright runs there and writes `test-results/` |
| `report.contradictions` | list of tables | no | none | state report section 5: each `[[report.contradictions]]` has `probe_file`, `probe_pattern` (a regex; when it matches, the code has changed), `doc`, `forbid` (text that doc must no longer hold), `why` and `cite` |
| `report.design_baseline` | text | no | empty (section 6 skipped) | state report section 6: the design baseline JSON |
| `report.design_checker` | text | no | empty | state report section 6: the design checker whose `BLOCKING` set it reads |
| `report.write_capable` | list | no | none | state report section 13: allow-listed tools that write files, so their code is a permission boundary |
| `deploy.draft_cmd` | text | no | empty | builds and deploys a staging draft; promote names it in its fix-it messages |
| `deploy.prod_cmd` | text | no | empty (step 13 stops, naming the key) | deploys production |
| `deploy.health_cmd` | text | no | empty (stops, naming the key) | the health check run before and after the deploy |
| `deploy.production_url` | text | no | `production` | where the real user works, named in the verify step |
| `tests.run_cmd` | text | no | `run_tests.py staging` | runs the full staging suite; promote appends the draft URL |
| `migrations.dir` | text | no | `migrations` | the database migrations folder |
| `migrations.run_where` | text | no | `the production database` | where a migration is run on production, as promote says it |
| `reviewer.stack` | text | no | empty | what the app is and how it is built and deployed; the reviewer agent reads it first |
| `reviewer.items` | list | no | none | this project's own failure modes, each one that has broken production; the reviewer checks them first |
| `netlify.site_id` | text | no | empty | supabase-netlify: the Netlify site whose deploy history the health check reads |
| `supabase.prod_ref` | text | no | empty | supabase-netlify: the production project ref the served page must carry |
| `supabase.staging_ref` | text | no | empty | supabase-netlify: the staging project ref that must never reach production |
| `build.cdn_pins` | table | no | empty | CDN dependencies the build pins, `"name" = "version"`; the health check confirms each |
| `staging_guards.dirs` | list | no | `["tests", "supabase/seeds"]` | supabase-netlify: folders whose every `*.sql` must carry the staging guard |
| `staging_guards.content_dirs` | list | no | `["tools"]` | supabase-netlify: folders whose `*.sql` is checked when its text says staging only |
| `promote.steps` | list of tables | yes | | the steps promote.py walks, each `[[promote.steps]]` with `name`, `shown` (the DEPLOY_CHECKLIST.md number it prints) and `title_words` (words that checklist step's title must hold) |

## Example

    [project]
    name = "Demo"
    repo_folder = "demo"
    # workspace and scratch take their defaults

    [version]
    file = "app/version.js"
    release_line = '^const RELEASE = '      # single quotes: a TOML literal string, no escaping

Smart CRM's full file is `tests/reference/smart-crm.sdlc.toml`.
