# sdlc-kit

The development process built on Smart CRM, packaged so any project can use it: plan, build, check on staging, then a promote that only the owner runs.

One repo, three parts:

| Part | Folder | What it is |
|---|---|---|
| Engine | `plugin/engine/`, `plugin/adapters/` | the scripts that check, ship and promote; a project runs them at a pinned version and never edits them |
| Claude Code plugin | `plugin/` | skills, the reviewer agent and the hooks that call the engine |
| Project files | `template/` | a Copier template: the files each project keeps and edits (`sdlc.toml`, the checklist, settings, lessons) |

Python 3.12, pinned with uv (`.python-version`). The engine imports only the standard library.

Status: 0.1.0 is being built (P1). Smart CRM adopts it at P2; until then nothing uses it. Setup and command reference come with P2 and P4.

## Run the tests

    cd ~/Workspace/sdlc-kit && uv run python -m unittest discover -s tests

## Configuration

Each project has one `sdlc.toml` at its root. Every key is listed in [docs/CONFIG.md](docs/CONFIG.md).
