# Changelog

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
