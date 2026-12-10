# sdlc.toml

Each project has one `sdlc.toml` at its root. Copier writes the first one from the answers to its questions; after that the file is the project's, and comments are welcome. The engine reads it through `plugin/engine/kitconfig.py`.

The engine stops, naming the key, when a required key is missing, a value has the wrong type, or a key is not in this list (so a typo cannot pass silently). `tests/test_kitconfig.py` fails if this list and `kitconfig.SCHEMA` disagree.

## Keys

| Key | Type | Required | Default | Meaning |
|---|---|---|---|---|
| `project.name` | text | yes | | the project's display name, as it appears in its version line |
| `project.repo_folder` | text | yes | | the project's folder name, as cloned |
| `project.workspace` | text | no | `~/Workspace/<repo_folder>` | where the project lives on the owner's Mac |
| `project.scratch` | text | no | `~/<repo_folder>-scratch` | the one scratch folder for dry runs, cleared each loop |

## Example

    [project]
    name = "Smart CRM"
    repo_folder = "smart-crm"
    # workspace and scratch take their defaults
