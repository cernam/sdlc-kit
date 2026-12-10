#!/usr/bin/env bash
# sdlc-kit P1 step 12 (CH0108 D10, D11): GitHub setup for both repos.
#
#   bash ~/Workspace/sdlc-kit/docs/setup/github_setup.sh --dry-run   prints every gh command, changes nothing
#   bash ~/Workspace/sdlc-kit/docs/setup/github_setup.sh             runs them
#
# Creates the private repo cernam/sdlc-kit from ~/Workspace/sdlc-kit and pushes
# main and dev; labels on both repos; a Project board per repo with a Stage
# field (Inbox, Up next, In progress, Shipped, Parked); milestones P2 to P5; and
# the kit issues of D11, in order. Safe to run again: an issue whose title is
# already in the repo is skipped, so numbers are never spent twice.
# Every object prints one CHECK line; Claude reads them at step 12.
set -euo pipefail

OWNER="cernam"
KIT_REPO="$OWNER/sdlc-kit"
APP_REPO="$OWNER/smart-crm"
KIT_DIR="$HOME/Workspace/sdlc-kit"
DRY=0
[ "${1:-}" = "--dry-run" ] && DRY=1

say() { printf '%s\n' "$*"; }
run() {                                   # print (to stderr, so a caller's >/dev/null keeps it), then run unless --dry-run
  say "+ $*" >&2
  if [ "$DRY" = 0 ]; then "$@"; fi
}
out() {                                   # print, then run and capture stdout
  say "+ $*" >&2
  if [ "$DRY" = 0 ]; then "$@"; else printf 'DRYRUN'; fi
}

# ---------------------------------------------------------------- 0. sign-in
if ! gh auth status >/dev/null 2>&1; then
  say "STOP gh is not signed in. Run: gh auth login"
  exit 1
fi
if ! gh auth status 2>&1 | grep -q "'project'"; then
  say "STOP gh needs the project scope for the boards. Run: gh auth refresh -s project"
  exit 1
fi
say "CHECK gh signed in with the project scope"

# ------------------------------------------------------------ 1. the kit repo
if gh repo view "$KIT_REPO" >/dev/null 2>&1; then
  say "CHECK repo $KIT_REPO exists; not created again"
else
  run gh repo create "$KIT_REPO" --private --source "$KIT_DIR" --remote origin \
      --description "The Smart CRM SDLC as a versioned Claude Code plugin, engine and Copier template"
  say "CHECK repo $KIT_REPO created (private)"
fi
run git -C "$KIT_DIR" push -u origin main dev
say "CHECK main and dev pushed to $KIT_REPO"

# ----------------------------------------------------------------- 2. labels
label() {                                 # repo name color description
  run gh label create "$2" --repo "$1" --color "$3" --description "$4" --force
}
for repo in "$KIT_REPO" "$APP_REPO"; do
  label "$repo" CH 5319e7 "Process, tooling or docs change"
  label "$repo" DF d73a4a "Defect"
  label "$repo" EN 0e8a16 "Enhancement"
done
for area in TOOL DOC TEST OPS ADAPTER; do label "$KIT_REPO" "$area" c5def5 "Area"; done
for area in AUTH DASH ACCT ACT RPT AI MAP DATA API UI TEST TOOL DOC OPS; do label "$APP_REPO" "$area" c5def5 "Area"; done
say "CHECK labels: CH DF EN on both; TOOL DOC TEST OPS ADAPTER on the kit; 14 areas on smart-crm"

# ----------------------------------------------------------------- 3. boards
board() {                                 # repo title
  local n
  n=$(gh project list --owner "$OWNER" --format json --jq ".projects[] | select(.title == \"$2\") | .number" 2>/dev/null || true)
  if [ -n "$n" ]; then
    say "CHECK board '$2' exists (#$n); not created again" >&2
  else
    n=$(out gh project create --owner "$OWNER" --title "$2" --format json --jq .number)
    run gh project field-create "$n" --owner "$OWNER" --name "Stage" --data-type SINGLE_SELECT \
        --single-select-options "Inbox,Up next,In progress,Shipped,Parked" >&2
    say "CHECK board '$2' created (#$n) with Stage: Inbox, Up next, In progress, Shipped, Parked" >&2
  fi
  run gh project link "$n" --owner "$OWNER" --repo "$1" >&2
  printf '%s' "$n"
}
KIT_BOARD=$(board "$KIT_REPO" "sdlc-kit")
APP_BOARD=$(board "$APP_REPO" "smart-crm")
say "CHECK boards linked: sdlc-kit #$KIT_BOARD, smart-crm #$APP_BOARD (smart-crm stays empty until P2)"

# ------------------------------------------------------------- 4. milestones
existing_ms=$(gh api "repos/$KIT_REPO/milestones?state=all" --jq '.[].title' 2>/dev/null || true)
milestone() {                             # title description
  if printf '%s\n' "$existing_ms" | grep -qxF "$1"; then
    say "CHECK milestone '$1' exists"
  else
    run gh api "repos/$KIT_REPO/milestones" -f title="$1" -f description="$2" >/dev/null
    say "CHECK milestone '$1' created"
  fi
}
milestone "P2" "Smart CRM adopts v0.1: no behaviour change; its state report matches line for line"
milestone "P3" "This week's lessons become v0.2, each proven on a real Smart CRM ticket"
milestone "P4" "Collaborator test, v0.3: a test account reaches staging and cannot promote"
milestone "P5" "Second project, v1.0: ProjectB runs on the kit with no core change"

# ----------------------------------------------------------------- 5. issues
# A new issue lands in the Stage column Inbox, not "No Stage" (CH0108 step 15).
STAGE_IDS=""
stage_inbox() {                           # project item id
  if [ -z "$STAGE_IDS" ]; then
    STAGE_IDS=$(out gh project field-list "$KIT_BOARD" --owner "$OWNER" --format json \
      --jq '.fields[] | select(.name == "Stage") | .id + " " + (.options[] | select(.name == "Inbox") | .id)')
    STAGE_PID=$(out gh project view "$KIT_BOARD" --owner "$OWNER" --format json --jq .id)
  fi
  run gh project item-edit --project-id "$STAGE_PID" --id "$1" \
      --field-id "${STAGE_IDS%% *}" --single-select-option-id "${STAGE_IDS##* }" >/dev/null
}

existing=$(gh issue list --repo "$KIT_REPO" --state all --limit 500 --json title --jq '.[].title' 2>/dev/null || true)
issue() {                                 # title labels milestone body
  if printf '%s\n' "$existing" | grep -qxF "$1"; then
    say "CHECK issue exists, skipped: $1"
    return
  fi
  local ms=() url
  [ -n "$3" ] && ms=(--milestone "$3")
  # ${ms[@]+"${ms[@]}"}: an empty array is "unbound" to macOS's bash 3.2 under set -u
  url=$(out gh issue create --repo "$KIT_REPO" --title "$1" --label "$2" ${ms[@]+"${ms[@]}"} --body "$4")
  item=$(out gh project item-add "$KIT_BOARD" --owner "$OWNER" --url "$url" --format json --jq .id)
  stage_inbox "$item"
  say "ISSUE ${url##*/} | $1"
}

issue "CH0016-TOOL-2610261557 Backups handled without a hand check" "CH,TOOL" "" \
"Moved from Smart CRM's backlog at sdlc-kit P1 (CH0108 D11), merged: CH0016-TOOL-2610261557, CH0097-TOOL-2611191859 and CH0080-TOOL-2611121046.

The same problem three times: backup sets that ship.py makes and clean_backups keeps, so they need a diff-and-delete by hand. CH0097 is its second real case (CH0105)."

issue "CH0077-TEST-2611091737 A review step for any project" "CH,TEST" "" \
"Moved from Smart CRM's backlog at sdlc-kit P1 (CH0108 D11). A review step that works for any project, not only Smart CRM."

issue "CH-TEST: Runner option, smoke set for early drafts and the full suite last" "CH,TEST" "" \
"The kit part of CH0053-TEST-2610301147 (Smart CRM keeps the part that tags its own transition tests). run_tests.py gains a smoke option for early drafts; promote step 6 still requires the full suite on the final draft."

issue "CH0069-DOC-2611062125 Collaborator front door" "CH,DOC" "P4" \
"Moved from Smart CRM's backlog at sdlc-kit P1 (CH0108 D11). The quick start a collaborator follows from a fresh clone; proven by the P4 test account."

issue "CH-TOOL: Two reviewer passes for data changes" "CH,TOOL" "P3" \
"the owner, Dec 10 2026 (CH0106 Q4): for data changes only, two reviewer passes in sequence, the second on the code after the first pass's fixes, with no separate final review. It adds a step against the remove-more-than-it-adds rule, by the owner's decision: a data mistake in production is the hardest to undo."

issue "CH-ADAPTER: Next.js + Vercel adapter" "CH,ADAPTER" "P5" \
"CH0106 Q1: waits until it can be applied to an existing project, ProjectB. The playbook's Part 4 rules (uv, ruff, mypy, pnpm) belong here, not in core."

issue "CH-TOOL: Smart CRM drops the six unused files" "CH,TOOL" "P2" \
"CH0106 Q3, answered yes: docs/validate.sh, tests/capture_rd11.js, tools/xlsx_to_seed.py, tools/smoke_test.py (and the checklist's 'smoke_test once wired' line), tools/migration_2a0_status_taxonomy.sql, tools/migration_b_soft_delete.sql. Removes lines only."

issue "CH-TEST: Asserting local database harness for migrations" "CH,TEST" "" \
"Waits (CH0106 Q4): it adds tooling. It found 8 draft defects before staging in EN0039. A supabase-netlify adapter item."

issue "CH-TOOL: Open Brain drawers, with the session-start check and a key check that never prints the key" "CH,TOOL" "P4" \
"One brain with a drawer per collaborator (decided Oct 31). Carries the Kit features rows that waited or moved here (CH0106): the Open Brain connection check at session start and the key check that never prints the key. Starts by reading how Open Brain is built today."

issue "CH-TOOL: Smart CRM adopts by copier copy plus the engine pin; first copier update proven" "CH,TOOL" "P2" \
"CH0108 D17. P2: copier copy with Smart CRM's answers, its sdlc.toml checked against tests/reference/smart-crm.sdlc.toml, the engine pinned (recommended: a git submodule at .sdlc-kit/), the @ import of CLAUDE.kit.md, its copies removed, tools/smart_crm_checks.py placed, the test files left in smart-crm (test_ship, test_promote, test_clean_backups, test_restore_backup, test_build_env, test_check_staging_guards) run against the kit, the Smart CRM golden compared line for line, and command paths such as tools/clean_backups in messages and skills updated in one pass. P3: the first copier update on a real kit change."

issue "CH-TOOL: ruff's undefined-name rule replaces check_names.py" "CH,TOOL" "P2" \
"CH0108 D18. ruff F821 does what check_names.py does. Removes about 220 lines (check_names.py and its test); adds a ruff call in the apply-script template and a pinned ruff in the dev tools. Must pass remove-more-than-it-adds on a real ticket."

issue "CH-TOOL: The pre-commit framework replaces install-hooks.sh and the pre-push wiring" "CH,TOOL" "P4" \
"CH0108 D18. A collaborator gets every hook with one command, versions pinned; also hosts Copier's .rej check. Removes install-hooks.sh (24 lines) and hand wiring; adds .pre-commit-config.yaml. Proven at P4 with the test account."

issue "CH-OPS: GitHub issue forms for the ticket template, and required checks on main" "CH,OPS" "P2" \
"CH0108 D18. Issue forms make the ticket template's fields required. Required status checks keep a red CI run off main, if the plan allows them on a private repo (the Plan's open question on branch protection)."

issue "CH-OPS: Dependabot offers each new kit version as a pull request" "CH,OPS" "P2" \
"CH0108 D18. Dependabot's gitsubmodule updates open a pull request when a new kit version exists; the owner merges only when he chooses. Confirm it works on a private repo and follows release tags, not every commit."

issue "CH-TEST: pytest runs the suite" "CH,TEST" "" \
"CH0108 D18. pytest runs the existing unittest suite unchanged and simplifies the fixture project with its temp-folder fixtures. Only when a test change needs it."

issue "DF-ADAPTER: health_check.py crashes when the netlify command is missing" "DF,ADAPTER" "" \
"Found at P1 step 9 (CH0108), not fixed there (D4: copied unchanged). check_production() runs the netlify CLI for the deploy history and means to warn 'netlify CLI not available', but a missing command raises FileNotFoundError and the health check stops. Fix: catch it and warn."

say "DONE $( [ "$DRY" = 1 ] && printf 'dry run: nothing was created' || printf 'GitHub setup complete' )"
