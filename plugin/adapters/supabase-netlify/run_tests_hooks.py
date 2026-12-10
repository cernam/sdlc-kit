"""
Supabase + Netlify adapter: run_tests.py's staging hooks (CH0108 D1).

Copied from the first project's run_tests.py at 2f6513e; the function bodies are
unchanged. plugin/engine/run_tests.py calls cleanup_e2e_accounts(env_file) before a
staging run and prints RATE_LIMIT_NOTE with the worker count. It binds ROOT and
TESTS_DIR first.

CLEANUP:
  Before a staging run, leftover "ZZZ E2E" accounts from previous runs are
  deleted. The suite creates them and never removes them — a single full run
  leaves ~14 behind, so they compound fast. They had reached 122 rows and were
  distorting every aggregate query run against the test user.

  Cleanup signs in as the ordinary test user and deletes through the normal
  RLS path — no service-role key, no privilege escalation. The test user can
  only ever delete its own rows, which is exactly the scope wanted.

  It runs BEFORE the tests, not after, so a failing run leaves its data in
  place for debugging. Skip with --no-cleanup.

WORKERS (TP1):
  staging runs 4 Playwright workers in parallel (about 2 min; serial was about
  6). That is only reliable while the staging Supabase project's
  "Rate limit for token refreshes" is 1000 per 5 min per IP (it was 150, and 4
  workers then failed with 429s at sign-in). Production is always 1 worker and
  refuses --workers. Override on staging with --workers N.

"""
import json
import urllib.error
import urllib.request
from pathlib import Path

# Bound by the engine before any call (CH0108 D2).
ROOT = Path(".")
TESTS_DIR = Path("tests")


ENV_LOCAL = Path("env.local.json")   # bound by the engine to ROOT / "env.local.json"

# The suite prefixes everything it creates with this.
E2E_PREFIX = "ZZZ E2E"


RATE_LIMIT_NOTE = ("Supabase staging 'Rate limit for token refreshes' = 1000 per 5 min "
                   "per IP (was 150; 4 workers failed with 429s at that value)")


def _post_json(url, payload, headers):
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", **headers},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode() or "{}")


def _delete(url, headers):
    req = urllib.request.Request(url, headers=headers, method="DELETE")
    with urllib.request.urlopen(req, timeout=30) as resp:
        body = resp.read().decode()
        return json.loads(body) if body.strip() else []


def cleanup_e2e_accounts(env_file):
    """
    Delete leftover "ZZZ E2E" accounts from previous staging runs.

    Deliberately NOT fatal. Cleanup is hygiene; the tests are the point. If
    this fails for any reason — network, credentials, a Supabase hiccup — say
    so and carry on rather than blocking a run that would otherwise be fine.

    Reads Supabase credentials from env.local.json (the same file build.py
    reads) rather than duplicating them into tests/.env. Always targets the
    STAGING project regardless of what the app source currently points at, so
    this can never touch production even mid-promote.
    """
    if not ENV_LOCAL.exists():
        print(f"  cleanup skipped: {ENV_LOCAL.name} not found")
        return

    try:
        cfg = json.loads(ENV_LOCAL.read_text())["staging"]
        sb_url = cfg["url"].rstrip("/")
        sb_key = cfg.get("publishable_key") or cfg["anon_key"]
    except (KeyError, json.JSONDecodeError) as e:
        print(f"  cleanup skipped: could not read staging config ({e})")
        return

    emails = test_user_emails(env_file)
    password = env_file.get("TEST_USER_PASSWORD")
    if not emails or not password:
        print("  cleanup skipped: TEST_USER_EMAIL(S) / TEST_USER_PASSWORD not in tests/.env")
        return

    # One pass per worker user (TP2): RLS confines each sign-in to its own
    # rows, so every user's leftovers need that user's token.
    for email in emails:
        _cleanup_one_user(sb_url, sb_key, email, password)
    _check_seed_prefix()


def _check_seed_prefix():
    """tests/seed_worker_users.sql excludes E2E rows by a literal prefix; if
    E2E_PREFIX ever changes without it, a seed would copy test rows into the
    new user's book. Warn, never block (TP4)."""
    seed = TESTS_DIR / "seed_worker_users.sql"
    if not seed.exists():
        return
    if f"'{E2E_PREFIX}%'" not in seed.read_text():
        print(f"  warning: {seed.relative_to(ROOT)} does not exclude '{E2E_PREFIX}%' — "
              f"its prefix has drifted from E2E_PREFIX in run_tests.py")


def _cleanup_one_user(sb_url, sb_key, email, password):
    try:
        auth = _post_json(
            f"{sb_url}/auth/v1/token?grant_type=password",
            {"email": email, "password": password},
            {"apikey": sb_key},
        )
        token = auth.get("access_token")
        if not token:
            print("  cleanup skipped: sign-in returned no access token")
            return

        # PostgREST `like` uses * as the wildcard. RLS confines this to the
        # signed-in user's own rows — it cannot reach anyone else's data.
        deleted = _delete(
            f"{sb_url}/rest/v1/accounts?name=like.{E2E_PREFIX.replace(' ', '%20')}*",
            {
                "apikey": sb_key,
                "Authorization": f"Bearer {token}",
                "Prefer": "return=representation",
            },
        )
        n = len(deleted)
        print(f"  cleanup: removed {n} leftover '{E2E_PREFIX}' account{'' if n == 1 else 's'} ({email})")

    except urllib.error.HTTPError as e:
        print(f"  cleanup skipped for {email}: HTTP {e.code} from Supabase ({e.reason})")
    except Exception as e:  # noqa: BLE001 — never let hygiene block a test run
        print(f"  cleanup skipped for {email}: {type(e).__name__}: {e}")



def test_user_emails(env_file):
    """Re-exported so the cleanup below finds it; the engine owns it."""
    return _ENGINE_TEST_USER_EMAILS(env_file)


_ENGINE_TEST_USER_EMAILS = None   # bound by the engine
