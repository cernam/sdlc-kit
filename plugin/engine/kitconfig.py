"""
kitconfig.py - finds the project and reads its sdlc.toml (CH0108 D2, D3).

Every engine calls this instead of working out paths from its own location:
the kit lives in one place and the project in another, so the project is
found from where the command is run.

    from kitconfig import load
    cfg = load()                  # finds the project, reads sdlc.toml
    cfg.root                      # the project folder, a Path
    cfg["project.name"]           # a required key, or its default

Every key the kit reads is declared once, in SCHEMA below, with its type,
whether it is required, its default and one line of meaning. docs/CONFIG.md
lists the same keys; tests/test_kitconfig.py fails if the two disagree.
An unknown key in sdlc.toml stops the run, so a typo cannot pass silently.

Standard library only (D8): tomllib needs Python 3.11 or later; the kit pins
3.12 with uv.
"""
import os
import subprocess
import tomllib
from pathlib import Path

CONFIG_FILE = "sdlc.toml"


class KitConfigError(Exception):
    """A project or config problem the person running the command must fix."""


class Key:
    def __init__(self, kind, doc, required=False, default=None, check=None):
        self.kind = kind          # str, int, bool, list or dict
        self.doc = doc
        self.required = required
        self.default = default    # a value, or a function of the loaded values
        self.check = check        # optional: value -> error text, or None


# One entry per key, "section.name". Engines add their keys here as they move
# into the kit (P1 step 8); docs/CONFIG.md gains the same row in the same edit.
SCHEMA = {
    "project.name": Key(str, "the project's display name, as it appears in its version line",
                        required=True),
    "project.repo_folder": Key(str, "the project's folder name, as cloned", required=True),
    "project.workspace": Key(str, "where the project lives on the owner's Mac",
                             default=lambda v: f"~/Workspace/{v['project.repo_folder']}"),
    "project.scratch": Key(str, "the one scratch folder for dry runs, cleared each loop",
                           default=lambda v: f"~/{v['project.repo_folder']}-scratch"),
    "project.commands": Key(dict, "how the project types a kit command, by name; a name left out is the kit's runner",
                            default={}, check=lambda v: next((f"{k} must be a non-empty text" for k, c in v.items()
                                                              if not isinstance(c, str) or not c.strip()), None)),
    "version.file": Key(str, "the file that holds the release line, relative to the project root",
                        required=True),
    "version.release_line": Key(str, "regex matching the release line in version.file (ship.py bumps it)",
                                required=True),
    "deploy.fingerprint_dirs": Key(list, "folders whose content fingerprints a draft build (promote step 6)",
                                   default=["src"]),
    "receipt.scope": Key(list, "folders whose diff a read receipt must cover", default=["src", "tests"]),
    "governance.allow_absent": Key(dict, "paths documents may cite that correctly do not exist, each with its reason",
                                   default={}),
    "project.adapter": Key(str, "the stack adapter in plugin/adapters/, or empty for none", default=""),
    "checks.source_file": Key(str, "the file the static checks read; default: version.file",
                              default=lambda v: v["version.file"]),
    "checks.order": Key(list, "every static check by name, in run order; empty: adapter, project, kit",
                        default=[]),
    "checks.project": Key(list, "the project's own check files: [[checks.project]] file = \"tools/x.py\"",
                          default=[], check=lambda v: _tables(v, {"file": str})),
    "version.prefix": Key(str, "the text before X.Y.Z in the release line; default: '<project.name> v'",
                          default=lambda v: f"{v['project.name']} v"),
    "version.also_in": Key(list, "other files that carry the same version string (bumped together)",
                           default=[]),
    "version.bump_dirs": Key(list, "folders whose change bumps the version; default: deploy.fingerprint_dirs",
                             default=lambda v: v["deploy.fingerprint_dirs"]),
    "backlog.file": Key(str, "the backlog file (until P2's GitHub Issues)", default="docs/BACKLOG.md"),
    "backlog.tool": Key(str, "the project's backlog script, run and read by ship, promote and pre_promote; "
                             "empty: no backlog checks", default=""),
    "backlog.shipped_anchor": Key(str, "the text that ends the Shipped table; ship.py adds rows above its blank line",
                                  default="", check=lambda v: None if (not v or "\n\n" in v)
                                  else "must contain a blank line (rows go in at it)"),
    "tests.dir": Key(str, "the E2E suite's folder (Playwright runs there)", default="tests"),
    "report.contradictions": Key(list, "pre_promote section 5: a document that still says what the code changed",
                                 default=[], check=lambda v: _tables(v, {"probe_file": str, "probe_pattern": str,
                                                                         "doc": str, "forbid": str, "why": str,
                                                                         "cite": str})),
    "report.design_baseline": Key(str, "pre_promote section 6: the design baseline JSON; empty: no section 6",
                                  default=""),
    "report.design_checker": Key(str, "pre_promote section 6: the design checker whose BLOCKING set it reads",
                                 default=""),
    "report.write_capable": Key(list, "pre_promote section 13: allow-listed tools that write files", default=[]),
    "deploy.draft_cmd": Key(str, "builds and deploys a staging draft (named in promote's fix-it messages)", default=""),
    "deploy.prod_cmd": Key(str, "deploys production (promote step 13)", default=""),
    "deploy.health_cmd": Key(str, "the health check promote runs before and after the deploy", default=""),
    "deploy.production_url": Key(str, "where the real user works, named in promote's verify step",
                                 default="production"),
    "tests.run_cmd": Key(str, "runs the full staging suite; promote appends the draft URL",
                         default="run_tests.py staging"),
    "migrations.dir": Key(str, "the database migrations folder", default="migrations"),
    "migrations.run_where": Key(str, "where a migration is run on production, as promote says it",
                                default="the production database"),
    "reviewer.stack": Key(str, "what the app is and how it is built and deployed, for the reviewer agent", default=""),
    "reviewer.items": Key(list, "this project's own failure modes, reviewed first", default=[]),
    "netlify.site_id": Key(str, "the Netlify site whose deploy history the health check reads", default=""),
    "supabase.prod_ref": Key(str, "the production Supabase project ref the served page must carry", default=""),
    "supabase.staging_ref": Key(str, "the staging Supabase project ref that must never reach production", default=""),
    "build.cdn_pins": Key(dict, "CDN dependencies the build pins: name = version", default={}),
    "staging_guards.dirs": Key(list, "folders whose every *.sql must carry the staging guard",
                               default=["tests", "supabase/seeds"]),
    "staging_guards.content_dirs": Key(list, "folders whose *.sql is checked when it says staging only",
                                       default=["tools"]),
    "promote.steps": Key(list, "the steps promote.py walks: name, the checklist number it prints, its title words",
                         required=True,
                         check=lambda v: _tables(v, {"name": str, "shown": int, "title_words": str})),
}


def _tables(items, fields):
    """Each item a table with exactly these fields and types; else the error."""
    for i, item in enumerate(items, 1):
        if not isinstance(item, dict) or set(item) != set(fields):
            return f"entry {i} must have exactly {sorted(fields)}"
        for f, kind in fields.items():
            if not _type_ok(item[f], kind):
                return f"entry {i}'s {f} must be a {kind.__name__}"
    return None


def project_root(cwd=None, env=None):
    """The project folder: $CLAUDE_PROJECT_DIR (hooks), else the git top-level
    of the current folder. Never the kit's own location."""
    env = os.environ if env is None else env
    given = env.get("CLAUDE_PROJECT_DIR")
    if given:
        root = Path(given)
        if not root.is_dir():
            raise KitConfigError(f"CLAUDE_PROJECT_DIR is {given}, which is not a folder")
        return root.resolve()
    here = Path(cwd) if cwd else Path.cwd()
    r = subprocess.run(["git", "-C", str(here), "rev-parse", "--show-toplevel"],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise KitConfigError(f"{here} is not inside a git project; "
                             f"cd into the project first (the one with {CONFIG_FILE})")
    return Path(r.stdout.strip()).resolve()


def other_repo(dirpath):
    """True when the folder holds a `.git` file: a submodule or worktree
    checkout, another repo's files (a project's pinned .sdlc-kit among them).
    A folder walk skips it, so the kit never reads its own copy as the
    project's (sdlc-kit #28). A `.git` folder, a nested clone, is not skipped."""
    return os.path.isfile(os.path.join(dirpath, ".git"))


def adapter_dir(cfg, plugin=None):
    """The adapter folder sdlc.toml [project] adapter names, or None when it
    names none (sdlc-kit #31). sdlc.toml is not an asked file in every project,
    and the kit runs code from this folder (dispatch's adapter commands, the
    adapter's static checks and staging hooks), so the name must be a plain
    folder in plugin/adapters: no path, no leading dot, nothing that resolves
    elsewhere. Anything else raises KitConfigError, which names the value.
    `plugin` is the caller's own plugin folder: a process that loads engines from
    more than one kit copy keeps the first kitconfig it imported, so the adapters
    folder is the caller's, as it was before this check (CH0116 step 9)."""
    name = cfg["project.adapter"]
    if not name:
        return None
    base = Path(plugin) if plugin is not None else Path(__file__).resolve().parent.parent
    adapters = (base / "adapters").resolve()
    path = adapters / name
    if (name != Path(name).name or name.startswith(".") or "\\" in name
            or not path.is_dir() or path.resolve().parent != adapters):
        raise KitConfigError(f"[project] adapter = {name!r} is not a folder in plugin/adapters")
    return path


def runner(root=None):
    """The kit's runner, plugin/bin/sdlc: relative to the project when the kit
    sits inside it (`.sdlc-kit/plugin/bin/sdlc`), else its full path."""
    run = Path(__file__).resolve().parent.parent / "bin" / "sdlc"
    if root is not None:
        try:
            return run.relative_to(Path(root).resolve()).as_posix()
        except ValueError:
            pass
    return str(run)


def command(name, cfg=None):
    """How the project types the kit's command `name` (sdlc-kit #21): its
    sdlc.toml [project.commands] entry when it has one, else the runner and
    the name. Every message that tells the reader to run a kit command prints
    this, so the message and the project's documents name the same command."""
    if cfg is None:
        try:
            cfg = load()
        except KitConfigError:
            return f"{runner()} {name}"
    return cfg["project.commands"].get(name) or f"{runner(cfg.root)} {name}"


def _flatten(table, prefix=""):
    """{'project': {'name': 'x'}} -> {'project.name': 'x'}. A table whose key
    is declared in SCHEMA as a dict stays whole."""
    out = {}
    for k, v in table.items():
        key = f"{prefix}{k}"
        if isinstance(v, dict) and SCHEMA.get(key, Key(None, "")).kind is not dict:
            out.update(_flatten(v, key + "."))
        else:
            out[key] = v
    return out


def _type_ok(value, kind):
    if kind is int:
        return isinstance(value, int) and not isinstance(value, bool)
    return isinstance(value, kind)


def _show(key):
    section, _, name = key.rpartition(".")
    return f"[{section}] {name}"


class Config:
    def __init__(self, root, values):
        self.root = root
        self.path = root / CONFIG_FILE
        self._values = values

    def __getitem__(self, key):
        if key not in SCHEMA:
            raise KeyError(f"{key} is not a kit config key (kitconfig.SCHEMA)")
        return self._values[key]

    def get(self, key, fallback=None):
        return self._values.get(key, fallback)


def load(root=None, cwd=None, env=None):
    """Read and check <project>/sdlc.toml. Stops, naming the key, on a missing
    required key, a wrong type or an unknown key."""
    root = Path(root).resolve() if root else project_root(cwd=cwd, env=env)
    path = root / CONFIG_FILE
    if not path.is_file():
        raise KitConfigError(f"no {CONFIG_FILE} in {root}; a project gets one from "
                             f"`uvx copier copy` of the kit's template")
    try:
        with path.open("rb") as f:
            raw = _flatten(tomllib.load(f))
    except tomllib.TOMLDecodeError as e:
        raise KitConfigError(f"{path}: not valid TOML: {e}") from None

    unknown = sorted(k for k in raw if k not in SCHEMA)
    if unknown:
        raise KitConfigError(f"{path}: unknown key {_show(unknown[0])}"
                             + (f" and {len(unknown) - 1} more" if len(unknown) > 1 else "")
                             + "; the keys are listed in the kit's docs/CONFIG.md")

    values = {}
    for key, spec in SCHEMA.items():
        if key in raw:
            if not _type_ok(raw[key], spec.kind):
                raise KitConfigError(f"{path}: {_show(key)} must be a {spec.kind.__name__}, "
                                     f"not {type(raw[key]).__name__}")
            problem = spec.check(raw[key]) if spec.check else None
            if problem:
                raise KitConfigError(f"{path}: {_show(key)}: {problem}")
            values[key] = raw[key]
        elif spec.required:
            raise KitConfigError(f"{path}: missing required key {_show(key)} ({spec.doc})")
    for key, spec in SCHEMA.items():          # defaults may read the values above
        if key not in values:
            values[key] = spec.default(values) if callable(spec.default) else spec.default
    return Config(root, values)
