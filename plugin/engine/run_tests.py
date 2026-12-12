#!/usr/bin/env python3
"""
run_tests.py — E2E test wrapper (sdlc-kit; CH0108 step 8)

Sits alongside build.py and health_check.py and matches their
ergonomics. Runs the Playwright suite against staging or production.

SAFETY RULE (enforced here, not just by convention):
  - staging     → full suite (mutating tests allowed; uses admin-test@example.com)
  - production  → ONLY @smoke-readonly tests. Mutating specs are never run
                  against production, so the real user's data is never touched.

CLEANUP AND WORKERS:
  The adapter named by sdlc.toml [project] adapter may clean up before a
  staging run and states the rate limit the worker count assumes
  (supabase-netlify: plugin/adapters/supabase-netlify/run_tests_hooks.py).
  Staging runs 4 Playwright workers by default; production is always 1 worker
  and refuses --workers.

Usage:
  python3 run_tests.py staging                # uses STAGING_URL from tests/.env
  python3 run_tests.py staging <draft-url>    # override URL (paste the deploy-draft URL)
  python3 run_tests.py staging --no-cleanup   # leave prior test accounts alone
  python3 run_tests.py staging <url> --workers 2   # override the worker count
  python3 run_tests.py production             # read-only smoke vs PROD_URL
  python3 run_tests.py production <url>       # override URL

Exit code is Playwright's: 0 = all green, non-zero = something failed
(so it slots into the loop as a hard gate before the promote).
"""

import datetime
import hashlib
import importlib.util
import json
import os
import sys
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import kitconfig  # noqa: E402

try:
    CFG = kitconfig.load()
except kitconfig.KitConfigError as e:
    sys.exit(f"run_tests.py: {e}")
ROOT = CFG.root
TESTS_DIR = ROOT / CFG["tests.dir"]


def load_env_file():
    """Minimal .env reader so we don't require python-dotenv."""
    env_path = TESTS_DIR / ".env"
    values = {}
    if env_path.exists():
        for line in env_path.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            values[k.strip()] = v.strip()
    return values


def test_user_emails(env_file):
    """The staging test users, one per worker when TEST_USER_EMAILS is set
    (comma-separated), else the single TEST_USER_EMAIL. Mirrors
    tests/e2e/helpers.js workerUser()."""
    raw = env_file.get("TEST_USER_EMAILS", "")
    emails = [e.strip() for e in raw.split(",") if e.strip()]
    if emails:
        return emails
    single = env_file.get("TEST_USER_EMAIL")
    return [single] if single else []


STAGING_DEFAULT_WORKERS = 4



def _hooks():
    """The adapter's staging hooks, if it has them (CH0108 D1)."""
    try:
        adapter_dir = kitconfig.adapter_dir(CFG, HERE.parent)   # sdlc-kit #31
    except kitconfig.KitConfigError as e:
        sys.exit(f"run_tests.py: {e}")
    if not adapter_dir:
        return None
    path = adapter_dir / "run_tests_hooks.py"
    if not path.exists():
        return None
    spec = importlib.util.spec_from_file_location("run_tests_hooks", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.ROOT, mod.TESTS_DIR = ROOT, TESTS_DIR
    mod.ENV_LOCAL = ROOT / "env.local.json"
    mod._ENGINE_TEST_USER_EMAILS = test_user_emails
    return mod


HOOKS = _hooks()


def split_workers(argv):
    """Pull '--workers N' / '--workers=N' out of argv. Returns (N or None, rest).
    Exits 2 on a missing, non-integer or non-positive value."""
    rest, workers, i = [], None, 0
    while i < len(argv):
        a = argv[i]
        raw = None
        if a == "--workers":
            raw = argv[i + 1] if i + 1 < len(argv) else ""
            i += 1
        elif a.startswith("--workers="):
            raw = a.split("=", 1)[1]
        else:
            rest.append(a)
        if raw is not None:
            if not raw.isdigit() or int(raw) < 1:
                print(f"--workers needs a whole number of 1 or more (got '{raw}').")
                sys.exit(2)
            workers = int(raw)
        i += 1
    return workers, rest


RUN_RECORD = TESTS_DIR / "test-results" / "run_tests.json"


def write_run_marker(target, base_url, returncode):
    """CH0090-TOOL-2611181905: record the run beside results.json, so promote.py step 6 can
    tell the full staging suite from a direct `npx playwright test <spec>`.
    Playwright empties test-results/ at the start of every run, so the record
    lives exactly as long as this run's results. A staging run here is always
    the full suite; one that ever takes a filter must say so in "suite"."""
    res = TESTS_DIR / "test-results" / "results.json"
    rec = {"target": target,
           "suite": "full" if target == "staging" else "@smoke-readonly",
           "base_url": base_url, "returncode": returncode,
           "results_sha256": hashlib.sha256(res.read_bytes()).hexdigest() if res.is_file() else None,
           "written": datetime.datetime.now().isoformat(timespec="seconds")}
    RUN_RECORD.parent.mkdir(parents=True, exist_ok=True)
    RUN_RECORD.write_text(json.dumps(rec, indent=2) + "\n", encoding="utf-8")


def main():
    workers_arg, rest = split_workers(sys.argv[1:])
    args = [a for a in rest if a not in ("--no-cleanup", "--verbose")]
    skip_cleanup = "--no-cleanup" in sys.argv
    verbose = "--verbose" in sys.argv

    if len(args) < 1 or args[0] not in ("staging", "production"):
        print(f"Usage: {kitconfig.command('run_tests', CFG)} [staging|production] [optional-url] "
              "[--no-cleanup] [--workers N] [--verbose]")
        sys.exit(2)

    target = args[0]
    url_override = args[1] if len(args) > 1 else None

    env_file = load_env_file()
    env = os.environ.copy()
    env.update(env_file)  # .env values available to Playwright

    # Resolve the base URL.
    if url_override:
        base_url = url_override
    elif target == "staging":
        base_url = env_file.get("STAGING_URL")
    else:
        base_url = env_file.get("PROD_URL")

    if not base_url:
        print(f"No URL for '{target}'. Set {'STAGING_URL' if target=='staging' else 'PROD_URL'} "
              f"in tests/.env or pass a URL as the 2nd argument.")
        sys.exit(2)

    env["E2E_BASE_URL"] = base_url

    # Worker count. Production is read-only smoke and always serial; it refuses
    # an override so a typo cannot fan production out. Staging defaults to 4.
    if target == "production":
        if workers_arg is not None:
            print("--workers is not allowed for production (always 1 worker).")
            sys.exit(2)
        workers = 1
    else:
        workers = workers_arg or STAGING_DEFAULT_WORKERS
    env["E2E_WORKERS"] = str(workers)
    # TP3: one updating progress line by default; --verbose restores the
    # per-test list view. The json and html reporters are unaffected.
    if verbose:
        env["E2E_REPORTER"] = "list"

    # Build the Playwright command.
    cmd = ["npx", "playwright", "test"]
    if target == "production":
        # SAFETY: production is read-only. Only the tagged smoke tests run.
        cmd += ["--grep", "@smoke-readonly"]
        print(f"→ PRODUCTION run (read-only smoke only) against {base_url}")
    else:
        print(f"→ STAGING run (full suite) against {base_url}")

    users = test_user_emails(env_file)
    print(f"  (test user{'s' if len(users) > 1 else ''}: {', '.join(users) or 'unset'})")
    if workers == 1:
        print("  workers: 1 (serial)")
    else:
        note = getattr(HOOKS, "RATE_LIMIT_NOTE", None)
        print(f"  workers: {workers}. Assumes {note}." if note else f"  workers: {workers}.")

    # Staging only. Production never accumulates test accounts because the
    # mutating specs never run there.
    if target == "staging" and not skip_cleanup and HOOKS is not None:
        HOOKS.cleanup_e2e_accounts(env_file)

    print()

    result = subprocess.run(cmd, cwd=str(TESTS_DIR), env=env)
    write_run_marker(target, base_url, result.returncode)

    if result.returncode == 0:
        print("\n✓ E2E PASSED.")
        if target == "staging":
            print("  Safe to proceed to the promote.")
    else:
        print("\n✗ E2E FAILED.")
        if target == "staging":
            print("  HARD STOP — do not promote. Run 'cd tests && npx playwright show-report' to see details.")
            print("  Test accounts from this run were left in place for debugging.")
        else:
            print("  Production smoke failed — investigate (not an auto-rollback).")

    sys.exit(result.returncode)


if __name__ == "__main__":
    main()
