#!/usr/bin/env bash
set -uo pipefail
cd "${CLAUDE_PROJECT_DIR:-.}" || exit 0
KIT="$(cd "$(dirname "$0")/.." && pwd)"
out="$(uv run --no-project --python 3.12 python "$KIT/engine/static_checks.py" 2>&1)"
rc=$?
ts="$(date '+%Y-%m-%d %H:%M:%S')"
if [ "$rc" -ne 0 ]; then
  echo "[$ts] GATE FAIL rc=$rc" >> .claude/gate.log
  echo "static_checks.py FAILED -- fix these before continuing:" 1>&2
  echo "$out" 1>&2
  exit 2
fi
echo "[$ts] gate pass" >> .claude/gate.log
echo "static_checks: passed (gate)" 1>&2
exit 0
