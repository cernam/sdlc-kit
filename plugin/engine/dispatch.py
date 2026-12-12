#!/usr/bin/env python3
"""
dispatch.py - the runner's second half (CH0115-TOOL-2612102100, sdlc-kit #21).

plugin/bin/sdlc finds uv and the project, then runs this on the kit's Python:

    dispatch.py <command> [args]

A command is a file in plugin/engine, or in the project's adapter folder
(sdlc.toml [project] adapter, a plain folder name in plugin/adapters, else
refused with exit 2: sdlc-kit #31), that runs as a program: it has a
`__main__` block or no .py suffix. The name is the file's stem. The file is
exec'd with the same arguments, so the terminal, the questions it asks and
its exit code pass straight through. An unknown or missing name lists the
commands and exits 2.
"""
import os
import sys
from pathlib import Path

ENGINE = Path(__file__).resolve().parent
ADAPTERS = ENGINE.parent / "adapters"
NOT_COMMANDS = {"dispatch", "kitconfig"}
sys.path.insert(0, str(ENGINE))
import kitconfig  # noqa: E402


def runnable(p):
    if not p.is_file() or p.stem in NOT_COMMANDS or p.name.startswith("."):
        return False
    if p.suffix == "":
        return os.access(p, os.X_OK)
    return p.suffix == ".py" and "__name__ == \"__main__\"" in p.read_text(encoding="utf-8")


def commands(folder):
    return {p.stem: p for p in sorted(folder.iterdir()) if runnable(p)} if folder.is_dir() else {}


def adapter_folder():
    """The project's adapter, or None when there is no project or no adapter.
    A name that is not a folder in plugin/adapters raises (sdlc-kit #31)."""
    try:
        cfg = kitconfig.load()
    except kitconfig.KitConfigError:
        return None
    return kitconfig.adapter_dir(cfg, ENGINE.parent)


def main(argv):
    engine = commands(ENGINE)
    name = argv[1] if len(argv) > 1 else ""
    target = engine.get(name)
    adapter = {}
    if target is None:
        try:
            folder = adapter_folder()
        except kitconfig.KitConfigError as e:
            print(f"sdlc: {e}", file=sys.stderr)
            return 2
        adapter = commands(folder) if folder else {}
        target = adapter.get(name)
    if target is None:
        if name:
            print(f"sdlc: no command {name!r}", file=sys.stderr)
        print("usage: sdlc <command> [args]\n  engine:  " + " ".join(engine)
              + ("\n  adapter: " + " ".join(adapter) if adapter else ""), file=sys.stderr)
        return 2
    os.execv(sys.executable, [sys.executable, str(target), *argv[2:]])


if __name__ == "__main__":
    sys.exit(main(sys.argv))
