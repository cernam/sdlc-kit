#!/usr/bin/env python3
"""
src_fingerprint.py - one fingerprint of the draft's source folders (CH0094-TOOL-2611191029).
sdlc-kit: the folders, the version file and its release line come from sdlc.toml.

build.py --deploy-draft records it in .last_draft.json with the draft's URL;
promote.py step 6 compares it with src/ as it is now, so a green run cannot
stand in for code edited after its draft was built. The release line of
version.file is left out: ship.py bumps it after the draft's suite has
run. Dot-files (.DS_Store) are left out too.
"""
import hashlib
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kitconfig  # noqa: E402


def fingerprint(root):
    root = Path(root)
    cfg = kitconfig.load(root)
    release_line = re.compile(cfg["version.release_line"].encode())
    files = [p for d in cfg["deploy.fingerprint_dirs"] for p in (root / d).rglob("*")]
    h = hashlib.sha256()
    for p in sorted(files):
        if not p.is_file() or any(part.startswith(".") for part in p.relative_to(root).parts):
            continue
        rel = p.relative_to(root).as_posix()
        data = p.read_bytes()
        if rel == cfg["version.file"]:
            data = b"".join(l for l in data.splitlines(True) if not release_line.match(l))
        h.update(rel.encode("utf-8") + b"\0" + data + b"\0")
    return h.hexdigest()


if __name__ == "__main__":
    try:
        print(fingerprint(kitconfig.project_root()))
    except kitconfig.KitConfigError as e:
        sys.exit(f"src_fingerprint.py: {e}")
