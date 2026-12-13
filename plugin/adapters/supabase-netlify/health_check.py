#!/usr/bin/env python3
"""
Environment health check, Supabase + Netlify adapter (sdlc-kit, CH0108).
The site, the database refs and the CDN pins come from sdlc.toml.

One command to verify the state of your code and deployments:
  - git: which branch, clean tree, dev vs main sync, unpushed commits
  - build: does the current source build and pass static checks
  - production: is the production site live, and what's the last deploy time
  - CDN pins: are all external dependencies pinned (no version drift risk)

Run:  python3 tools/health_check.py

This is a READ-ONLY status report. It changes nothing. Run it anytime to
answer "are dev and production good?"
"""
import os
import re
import shutil
import subprocess
import sys
import json
import urllib.request

ENGINE = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "engine")
sys.path.insert(0, ENGINE)
import kitconfig  # noqa: E402

try:
    CFG = kitconfig.load()
except kitconfig.KitConfigError as e:
    sys.exit(f"health_check.py: {e}")
ROOT = str(CFG.root)
SITE_ID = CFG["netlify.site_id"]
SITE = CFG["deploy.production_url"]
PROD_URL = SITE if SITE.startswith("http") else f"https://{SITE}"
# Supabase project refs. Both are public by design — the publishable key and
# URL ship in the page source and RLS is the boundary (see tests/RUBRICS.md).
# These exist so the DEPLOYED html can be checked, not just the local source.
PROD_DB_REF = CFG["supabase.prod_ref"]
STAGING_DB_REF = CFG["supabase.staging_ref"]   # must NEVER appear in production HTML

# Expected pinned versions (update if you intentionally bump them)
EXPECTED_PINS = CFG["build.cdn_pins"]   # sdlc.toml [build.cdn_pins]
BABEL_PIN = EXPECTED_PINS.get("@babel/standalone", "")

GREEN = "\033[92m"; RED = "\033[91m"; YELLOW = "\033[93m"; DIM = "\033[2m"; RESET = "\033[0m"

def ok(msg):   print(f"  {GREEN}OK{RESET}   {msg}")
def warn(msg): print(f"  {YELLOW}WARN{RESET} {msg}")
def bad(msg):  print(f"  {RED}FAIL{RESET} {msg}")

def run(cmd, cwd=ROOT):
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)

# ---------------------------------------------------------------
def section(title):
    print(f"\n{title}")
    print("-" * len(title))

def check_git():
    section("GIT STATUS")
    branch = run(["git", "branch", "--show-current"]).stdout.strip()
    print(f"  current branch: {branch}")

    status = run(["git", "status", "--porcelain"]).stdout.strip()
    if status:
        warn(f"working tree has uncommitted changes:\n{DIM}{status}{RESET}")
    else:
        ok("working tree clean")

    # commits on dev not yet in main
    run(["git", "fetch", "--quiet"])
    unmerged = run(["git", "log", "--oneline", "main..dev"]).stdout.strip()
    if unmerged:
        warn(f"dev has commits not yet merged to main (not in production):\n{DIM}{unmerged}{RESET}")
    else:
        ok("dev and main are in sync (nothing unshipped)")

    # unpushed commits on current branch
    unpushed = run(["git", "log", "--oneline", "@{u}.."]).stdout.strip()
    if unpushed:
        warn(f"local commits not pushed to GitHub:\n{DIM}{unpushed}{RESET}")
    else:
        ok("local branch is pushed to GitHub")

def check_cdn_pins():
    section("CDN VERSION PINS")
    build_py = os.path.join(ROOT, "build.py")
    if not os.path.exists(build_py):
        bad("build.py not found")
        return
    with open(build_py) as f:
        content = f.read()
    # Find any unpinned-looking CDN urls (major-only or no version)
    for dep, version in EXPECTED_PINS.items():
        if version in content:
            ok(f"{dep} pinned to {version}")
        else:
            # is it present at all but unpinned?
            if dep in content:
                warn(f"{dep} present but NOT pinned to {version} — check for version drift risk")
            else:
                warn(f"{dep} not found in build.py (may have changed)")
    # Flag any react@<major-only> patterns
    loose = re.findall(r"(react(?:-dom)?@\d+)(?=/)", content)
    loose = [l for l in loose if not re.search(re.escape(l) + r"\.\d", content)]
    if loose:
        warn(f"possible major-only (unpinned) react refs: {set(loose)}")

def check_credentials():
    # CH0087-OPS-2611180920: build.py writes the URL and key into the page from env.local.json,
    # so the source must hold none and the file must hold both environments.
    section("SUPABASE CREDENTIALS (written by build.py)")
    source = CFG["checks.source_file"]
    with open(os.path.join(ROOT, source)) as f:
        src = f.read()
    if re.search(r"https://[a-z0-9]+\.supabase\.co", src):
        bad(f"{source} holds a Supabase URL; build.py writes it into the page")
    else:
        ok(f"{source} holds no Supabase URL; build.py writes it")
    try:
        with open(os.path.join(ROOT, "env.local.json")) as f:
            envs = json.load(f)
    except (OSError, ValueError) as e:
        bad(f"env.local.json cannot be read ({e}); build.py will refuse to build")
        return
    for name in ("production", "staging"):
        if isinstance(envs.get(name), dict) and envs[name].get("url"):
            ok(f"env.local.json has a {name} url")
        else:
            bad(f"env.local.json has no {name} url; build.py will refuse to build")

def check_build_and_static():
    section("BUILD + STATIC CHECKS")
    static = os.path.join(ENGINE, "static_checks.py")
    if os.path.exists(static):
        result = run([sys.executable, static])
        if result.returncode == 0:
            ok("static_checks.py passed")
        else:
            bad("static_checks.py FAILED — run it directly to see details")
    else:
        warn(f"{static} not found")

def check_production():
    section(f"PRODUCTION ({SITE})")
    # Is the site reachable and serving HTML?
    try:
        req = urllib.request.Request(PROD_URL, headers={"User-Agent": "health-check"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            html = resp.read().decode("utf-8", errors="ignore")
            if resp.status == 200:
                ok(f"{PROD_URL} responds 200")
            else:
                warn(f"{PROD_URL} responded {resp.status}")
            # Check the Babel pin is in the served HTML (proves the fix deployed)
            if BABEL_PIN and f"@babel/standalone@{BABEL_PIN}" in html:
                ok(f"production HTML has Babel pinned to {BABEL_PIN}")
            elif "@babel/standalone/babel.min.js" in html:
                bad("production still has UNPINNED Babel — the blank-screen risk is LIVE")
            else:
                warn("could not find Babel script in production HTML")
            # Root div present
            if 'id="root"' in html:
                ok("production HTML has app root element")
            # The credential check that actually matters. check_credentials()
            # reads the app source — the file on THIS machine, which says nothing
            # about what users are served. A staging URL reaching production
            # is the exact failure build.py's page check exists to prevent,
            # and nothing verified the result until this was added.
            if STAGING_DB_REF in html:
                bad("PRODUCTION IS SERVING THE STAGING DATABASE. The real user is "
                    "reading and writing the wrong Supabase project. Rebuild "
                    "from main with production credentials and redeploy NOW.")
            elif PROD_DB_REF in html:
                ok("production HTML carries the production Supabase URL")
            else:
                bad("no recognised Supabase URL in the production HTML: the "
                    "page runs local-only (CH0087-OPS-2611180920). Redeploy from main with "
                    "python3 build.py --deploy")
    except Exception as e:
        bad(f"could not reach {PROD_URL}: {e}")

    # Last Netlify deploy time. CH0121 (sdlc-kit #16): a missing command is a
    # warning, not a FileNotFoundError that ends the health check.
    if not shutil.which("netlify"):
        warn("netlify CLI not installed - skipped deploy history")
        return
    result = run(["netlify", "api", "listSiteDeploys", "--data", json.dumps({"site_id": SITE_ID})])
    if result.returncode == 0:
        try:
            deploys = json.loads(result.stdout)
            if deploys:
                last = deploys[0].get("created_at", "unknown")
                state = deploys[0].get("state", "unknown")
                print(f"  last deploy: {last} (state: {state})")
        except Exception:
            warn("could not parse Netlify deploy history")
    else:
        warn("netlify CLI not available or not logged in — skipped deploy history")

def main():
    print("=" * 55)
    print(f"  {CFG['project.name']} — Environment Health Check")
    print("=" * 55)
    check_git()
    check_cdn_pins()
    check_credentials()
    check_build_and_static()
    check_production()
    print("\n" + "=" * 55)
    print("  Done. Review any WARN/FAIL lines above.")
    print("=" * 55)

if __name__ == "__main__":
    main()
