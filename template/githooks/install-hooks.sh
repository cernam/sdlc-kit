#!/usr/bin/env bash
#
# Installs the tracked git hooks into .git/hooks/ via symlink.
# Run once from the repo root:  bash githooks/install-hooks.sh
#
# Symlinking (not copying) means the hook stays in sync with the tracked
# version in githooks/ — edit githooks/pre-push and every push uses the update.

set -euo pipefail

REPO_ROOT="$(git rev-parse --show-toplevel)"
cd "$REPO_ROOT"

if [ ! -d .git/hooks ]; then
  echo "✗ .git/hooks not found — are you in the repo root?"
  exit 1
fi

ln -sf ../../githooks/pre-push .git/hooks/pre-push
chmod +x githooks/pre-push

echo "✓ Installed pre-push hook (symlinked .git/hooks/pre-push → githooks/pre-push)"
echo "  Every 'git push' now runs static_checks.py first."
echo "  Bypass deliberately with: git push --no-verify"
