# Changelog

## 0.2.4

CH0122: the kit's content is ready to publish. Proven on Smart CRM, whose suites are unchanged.

- The template's SDLC.md names no project's growth plan, and copier.yml offers no project's defaults: `version_file` and `owner` are required answers (#17).
- The engine, skills and adapter address the owner by role, not by name.
- tests/test_content.py keeps key-shaped strings out of every file, and one project's or person's names out of the kit (held as hashes).
- The Smart CRM reference config and goldens carry example values for the project's own domain, Netlify site id and Supabase refs.
- MIT licence; docs/setup/github_setup.sh, the one-time setup of the private repo, leaves the kit.

## 0.2.3

CH0121-TOOL-2612131614: two crashes fixed (#20, #16) and one uv (#26); the first release under the tiered proof (unit tests reproducing each crash, a mutation run per fix, one review before the first commit, Smart CRM's suites after the pin).

- promote runs without a backlog file (#20, widened): with no file and no `[backlog] tool`, step 10 skips the Shipped-row check, step 12 cannot tell and asks whether to deploy, and step 16b skips the header, Shipped-row and Inbox parts but still commits a migration-state change and prints the promote's follow-ups as not filed. With the tool set and the file missing, each stops naming the file.
- health_check warns `netlify CLI not installed` instead of crashing when the command is missing (#16).
- CI runs the Mac's uv, Homebrew's (#26).

## 0.2.2

CH0120-TOOL-2612121311: CH0116's review findings (#35 to #37). Proven on Smart CRM, which moves its pin from 0.2.1 with every command's output unchanged but the section 13 pin flag.

- The ship's CHECKPOINTS check reads each quote only from the lines below its reference and before the next one, never from the reference line; needs three distinct references; and finds the quote within two lines of the line cited, naming the line where it was found when it is further (#35).
- Both CLAUDE.md examples quote every line, and a test parses them with the check's own parser (#35).
- The runner's fallback takes the kit's parent folder as the project only when it holds sdlc.toml (#36).
- The ship test proves the outside-project refusal with a real file and a symlink; the runner's dispatch test plants a Python command (#37).

## 0.2.1

CH0116-TOOL-2612111131: CH0115's review findings (#29 to #33), and the ship enforces the CHECKPOINTS block. Proven on Smart CRM, which moves its pin from 0.2.0 with every command's output unchanged but the section 13 flag and its test_ship's two new checks.

- The template's deny list keeps `python3 promote.py` and `python3 */promote.py` beside the runner's two lines (#29).
- The template sets `[report] write_capable` in the runner's form, so section 13 can flag a writer's change and a moved pin in a new project (#30).
- `[project] adapter` must be a plain folder in plugin/adapters: one check, `kitconfig.adapter_dir()`, for dispatch, static_checks and run_tests (#31).
- The runner takes the folder holding the kit as the project when the kit is no registered submodule and that folder is its own work tree's top (#32).
- The runner's stray-config test plants a uv.toml uv cannot parse; the apply-script template undoes the write and removes its backup set after any failure once it has written (#33).
- `ship` refuses a plan without a `## CHECKPOINTS` block of at least three `<path>:<line>` lines whose quotes are in their files.
- The template asks before an edit to `sdlc.toml`, which chooses the files allow-listed commands run (CH0117-TOOL-2612111131).

## 0.2.0

P3a (CH0115-TOOL-2612102100): the kit settles how its commands are run. Proven on Smart CRM, which moves its pin from 0.1.0 with every command's output unchanged but the governance count and the section 13 flags.

- `plugin/bin/sdlc <command> [args]`, the kit's runner (#21): finds uv (PATH, then Homebrew's and ~/.local/bin), runs the command on the kit's Python 3.12, and takes the project to be the one holding the kit when the kit is its submodule. `sdlc` alone lists the commands, which come from the engine folder and the project's adapter.
- `[project.commands]` in sdlc.toml (#21): how the project types each kit command; a message that tells you to run one prints it, else the runner's form.
- The template's build.py runs `sdlc src_fingerprint` instead of importing the engine (#22), so it runs on any python3. 0.1.0's template imported a file it never gave a new project.
- The runner runs `uv run --no-config` (#27): a stray uv.toml or user config no longer changes how the kit runs.
- State report section 13 flags a moved kit pin when an allow-listed tool writes files (#27).
- The governance check and section 7 skip a folder holding a `.git` file, a submodule or worktree (#28).

## 0.1.0 (unreleased)

P1 skeleton (CH0108-TOOL-2612100934): the Smart CRM SDLC's approved pieces, with Smart CRM's values in `sdlc.toml`. Unproven on a project until P2, when Smart CRM adopts it. The architect skill and the design-stage templates are new text, unproven until P2 writes Smart CRM's ARCHITECTURE.md with them.
