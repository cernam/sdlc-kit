#!/usr/bin/env python3
"""
Smart CRM build script.

Reads:
  src/app.jsx              — React app source (JSX, runtime-compiled by Babel)
  src/styles.css           — All CSS (mobile-first design system)
  src/seed_accounts.json   — 67 Houston ASC seed accounts
  assets/icon-180.png      — Apple touch icon (180×180)
  assets/icon-192.png      — PWA icon (192×192)

Writes:
  dist/smart-crm.html      — Single self-contained file ready to deploy

Flags:
  --deploy           Build, then deploy dist/ to Netlify (requires netlify-cli)
  --deploy-draft     Build, deploy as a draft preview (does not go live), then
                     run the E2E suite against that draft. Red exits non-zero.
  --no-tests         With --deploy-draft: skip the suite, deliberately.

Environment (CH0087-OPS-2611180920): the page gets its Supabase URL and key from
env.local.json, written in by this script: staging for a plain build and
--deploy-draft, production for --deploy. No flag chooses otherwise, so no
command can build a production draft. src/app.jsx holds neither value.
"""
import argparse
import base64
import json
import os
import re
import subprocess
import sys
import time
import urllib.request

def run_static_checks():
    """Run static checks; return True if they pass (or are skipped)."""
    checks = os.path.join(ROOT, "tools", "static_checks.py")
    if not os.path.exists(checks):
        print("  (no static_checks.py found, skipping)")
        return True
    result = subprocess.run([sys.executable, checks], cwd=ROOT)
    return result.returncode == 0

ROOT = os.path.dirname(os.path.abspath(__file__))

# A production deploy ships whatever is in the working tree, so the tree must
# be exactly what main says it is. Added Oct 5 2026 after a commit failed on a
# multi-line -m, the steps after it were typed one at a time, and RD3b reached
# smart-crm.example with no commit behind it. The deploy is the last place this can
# be caught, so it is caught here, not only in the checklist prose.
def _git(*args):
    return subprocess.run(["git", "--no-optional-locks", *args], cwd=ROOT,
                          capture_output=True, text=True).stdout


def tree_is_promotable():
    """--deploy refuses unless it is on main and no tracked file differs from
    HEAD. Untracked files do not count, so a transient apply script in the
    root does not block a deploy. A Supabase URL in src/app.jsx is refused by
    static_checks check 9, which --deploy runs next, and check_page refuses a
    built page carrying the other environment's project (CH0088-OPS-2611180922)."""
    problems = []
    branch = _git("rev-parse", "--abbrev-ref", "HEAD").strip()
    if branch != "main":
        problems.append(f"on '{branch}', not main (DEPLOY_CHECKLIST step 12)")
    dirty = [line[3:] for line in
             _git("status", "--porcelain", "--untracked-files=no").splitlines()]
    if dirty:
        problems.append("uncommitted changes in: " + ", ".join(dirty))
    if problems:
        print("\n✗ Not promotable. The deploy ships the working tree, so the")
        print("  tree must be what main says it is:")
        for p in problems:
            print("    - " + p)
        print("  Commit on dev, merge to main, then deploy.")
        return False
    return True


def read(path):
    with open(os.path.join(ROOT, path), 'r', encoding='utf-8') as f:
        return f.read()

def read_b64(path):
    with open(os.path.join(ROOT, path), 'rb') as f:
        return base64.b64encode(f.read()).decode('ascii')


# CH0087-OPS-2611180920: the Supabase URL and key are written into the page here, for the
# environment the mode names, so src/app.jsx holds neither and nothing rewrites
# it. Every refusal below stops before a page is written.
ENV_FILE = os.path.join(ROOT, "env.local.json")
ENV_NAMES = ("staging", "production")
SUPABASE_URL_RE = re.compile(r"^https://([a-z0-9]+)\.supabase\.co$")


def env_problem(msg):
    print(f"\n✗ Environment: {msg}")
    print("  The values come from env.local.json (SDLC.md, Environments). Nothing was built.")
    sys.exit(1)


def _jwt_role(key):
    """The role claim of a legacy JWT key; None when the key is not a JWT."""
    parts = key.split(".")
    if len(parts) != 3 or not key.startswith("eyJ"):
        return None
    try:
        body = parts[1] + "=" * (-len(parts[1]) % 4)
        return json.loads(base64.urlsafe_b64decode(body)).get("role")
    except (ValueError, AttributeError):
        return "unreadable"


def load_env(name):
    """The URL, key and project ref for `name`, and the other environment's
    ref. Both entries are checked every time: a bad production entry stops a
    staging build too, so it is found before the day it matters."""
    if name not in ENV_NAMES:
        env_problem(f"unknown environment {name!r}.")
    try:
        with open(ENV_FILE, encoding="utf-8") as f:
            envs = json.load(f)
    except FileNotFoundError:
        env_problem("env.local.json not found in the repo root.")
    except ValueError as e:
        env_problem(f"env.local.json is not valid JSON ({e}).")
    found = {}
    for n in ENV_NAMES:
        c = envs.get(n) if isinstance(envs, dict) else None
        if not isinstance(c, dict):
            env_problem(f"no '{n}' entry.")
        url = str(c.get("url") or "").strip()
        m = SUPABASE_URL_RE.match(url)
        if not m:
            env_problem(f"'{n}' url {url!r} is not https://<ref>.supabase.co "
                        "(bare domain: no path, no /rest/v1).")
        key = str(c.get("publishable_key") or c.get("anon_key") or "").strip()
        if not key:
            env_problem(f"'{n}' has no publishable_key or anon_key.")
        if key.startswith("sb_secret_") or _jwt_role(key) not in (None, "anon"):
            env_problem(f"'{n}' key is not a public key; a secret or service-role "
                        "key never goes in a page.")
        found[n] = (m.group(1), url, key)
    if found["staging"][0] == found["production"][0]:
        env_problem("staging and production name the same Supabase project.")
    other = "production" if name == "staging" else "staging"
    ref, url, key = found[name]
    return {"name": name, "ref": ref, "url": url, "key": key,
            "other_ref": found[other][0]}


def page_problem(html, env):
    """None when the page carries this environment's URL and key and not the
    other environment's project; otherwise what is wrong with it."""
    if env["url"] not in html or env["key"] not in html:
        return f"it does not carry the {env['name']} URL and key"
    if env["other_ref"] in html:
        return f"it carries the other environment's project ({env['other_ref'][:8]}...)"
    return None


def check_page(html, env, what):
    p = page_problem(html, env)
    if p:
        print(f"\n✗ {what} is wrong for {env['name'].upper()}: {p}. Nothing was deployed.")
        sys.exit(1)


def record_draft(url):
    """CH0094-TOOL-2611191029: the latest draft and a fingerprint of the src/ it was built from,
    for promote.py step 6. In the repo root, ignored by git, and not in dist/,
    which Netlify publishes. Written before the suite runs: Playwright empties
    tests/test-results/ at the start of every run."""
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    from src_fingerprint import fingerprint
    rec = {"url": url, "src_fingerprint": fingerprint(ROOT),
           "written": time.strftime("%Y-%m-%dT%H:%M:%S")}
    with open(os.path.join(ROOT, ".last_draft.json"), "w", encoding="utf-8") as f:
        json.dump(rec, f, indent=2)
        f.write("\n")
    print(f"  Draft recorded for promote.py step 6: {url}")


def check_served(url, env):
    """After a deploy: fetch the page Netlify serves and check it as the build
    was checked (CH0087-OPS-2611180920, covering CH0083). A fetch that fails is a failure."""
    last = None
    for _ in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "smart-crm-build"})
            with urllib.request.urlopen(req, timeout=15) as r:
                html = r.read().decode("utf-8", errors="replace")
            last = page_problem(html, env)
            if last is None:
                print(f"✓ Served page carries {env['name'].upper()} "
                      f"({env['ref'][:8]}...), not {env['other_ref'][:8]}...")
                return
        except OSError as e:
            last = f"it could not be fetched ({e})"
        time.sleep(3)
    print(f"\n✗ The served page at {url} is wrong for {env['name'].upper()}: {last}.")
    print("  The suite did not run. Open the URL and look before anything else.")
    sys.exit(1)


def build(env):
    app_js = read('src/app.jsx')
    env_json = json.dumps({"SUPABASE_URL": env["url"], "SUPABASE_ANON_KEY": env["key"]})
    css = read('src/styles.css')
    icon_180 = read_b64('assets/icon-180.png')
    icon_192 = read_b64('assets/icon-192.png')

    html = f"""<!DOCTYPE html>
<!--
  Smart CRM v2.9.4
  Built and maintained by the owner, independent consultant.
-->
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="format-detection" content="telephone=no">
<title>Smart CRM</title>

<!-- iOS PWA -->
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-title" content="Smart CRM">
<meta name="apple-mobile-web-app-status-bar-style" content="default">
<meta name="theme-color" content="#1B3A6B">
<link rel="apple-touch-icon" href="data:image/png;base64,{icon_180}">
<link rel="icon" type="image/png" href="data:image/png;base64,{icon_180}">

<!-- Fonts -->
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,400;9..144,500;9..144,600;9..144,700&family=DM+Sans:wght@400;500;600;700&display=swap" rel="stylesheet">

<style>
{css}
</style>
</head>
<body>
<div id="root"></div>

<!-- React -->
<script crossorigin src="https://unpkg.com/react@18.3.1/umd/react.production.min.js"></script>
<script crossorigin src="https://unpkg.com/react-dom@18.3.1/umd/react-dom.production.min.js"></script>
<script src="https://unpkg.com/@babel/standalone@7.24.7/babel.min.js"></script>

<!-- Supabase JS SDK (browser-direct database access with Row Level Security) -->
<script src="https://cdn.jsdelivr.net/npm/@supabase/supabase-js@2.45.4"></script>

<!-- Supabase project for this build (CH0087-OPS-2611180920): written by build.py, never in src/ -->
<script>window.SMART_CRM_ENV = {env_json};</script>
<script type="text/babel" data-presets="react">
{app_js}
</script>
</body>
</html>
"""

    check_page(html, env, "The built page")
    out_path = os.path.join(ROOT, 'dist', 'index.html')
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, 'w', encoding='utf-8') as f:
        f.write(html)
    size_kb = len(html) / 1024
    print(f"✓ Built dist/index.html ({size_kb:.1f} KB)")
    print(f"  Environment: {env['name'].upper()} ({env['ref'][:8]}...)")
    return out_path


# A Netlify deploy URL: https://<deploy-id>--<site>.netlify.app
DEPLOY_URL_RE = re.compile(r"https://[0-9a-f]{8,}--[A-Za-z0-9._-]+\.netlify\.app")


def _draft_url(output):
    """Pull the draft URL out of netlify's output.

    A draft deploy prints more than one matching URL (the unique deploy URL as
    well as the draft URL), so prefer a line that says 'draft' and fall back to
    the last match. Returns None if nothing matched - the caller treats that as
    a failure, not as a licence to skip the tests."""
    hits = []
    for line in output.splitlines():
        m = DEPLOY_URL_RE.search(line)
        if not m:
            continue
        hits.append(m.group(0))
        if "draft" in line.lower():
            return m.group(0)
    return hits[-1] if hits else None


def deploy(prod=True):
    """Push dist/ to Netlify using the netlify CLI.
    Requires netlify-cli installed and a prior `netlify link` to associate
    this directory with your site.

    Returns the deploy URL the CLI printed, or None if it could not be read.
    The output is streamed to the terminal as it arrives AND buffered, so the
    live progress is unchanged and the URL is still available afterwards."""
    args = ['netlify', 'deploy']
    if prod:
        args.append('--prod')
    print(f"→ Running: {' '.join(args)}")
    buf = []
    try:
        proc = subprocess.Popen(args, cwd=ROOT, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True, bufsize=1)
    except FileNotFoundError:
        print("\n✗ netlify CLI not found. Install it first:")
        print("    npm install -g netlify-cli")
        print("    netlify login")
        print("    netlify link    # one-time, links this folder to your Netlify site")
        sys.exit(1)
    for line in proc.stdout:
        sys.stdout.write(line)
        sys.stdout.flush()
        buf.append(line)
    code = proc.wait()
    if code != 0:
        print(f"\n✗ Deploy failed (exit code {code}).")
        print("  If this is your first deploy from this folder, run: netlify link")
        sys.exit(code)
    print("✓ Deploy complete.")
    return _draft_url("".join(buf))


def run_e2e(url):
    """Run the E2E suite against the draft just deployed. True if green.

    The gate lives HERE and not on the production deploy on purpose: a draft
    serves nobody, so a red suite costs nothing; production must never be held
    by anything that could stand between the user and a fix."""
    runner = os.path.join(ROOT, "run_tests.py")
    if not os.path.exists(runner):
        print("  (run_tests.py not found - suite skipped)")
        return True
    print(f"\n→ E2E suite against the draft:\n    {url}")
    result = subprocess.run([sys.executable, runner, "staging", url], cwd=ROOT)
    if result.returncode == 0:
        return True
    print("\n✗ E2E FAILED. The draft is still up and can be opened:")
    print(f"    {url}")
    print("\n  What failed and why, machine-readable:")
    print("    tests/test-results/results.json")
    print("  Screenshot, trace and video per failing test:")
    print("    tests/test-results/<test-name>/")
    print("  Human view:")
    print("    cd tests && npx playwright show-report")
    print("\n  Then decide, per tests/RUBRICS.md: a real defect (fix the code),")
    print("  a behaviour that legitimately changed (update the test), or a")
    print("  flake (say so, with the evidence).")
    return False


def main():
    p = argparse.ArgumentParser(description="Build (and optionally deploy) Smart CRM")
    p.add_argument('--deploy', action='store_true', help='Deploy to Netlify production after building')
    p.add_argument('--deploy-draft', action='store_true', help='Deploy a draft preview (does not go live), then run the E2E suite against it')
    p.add_argument('--no-tests', action='store_true', help='With --deploy-draft: skip the E2E suite. Deliberate, and visible in the command you typed.')
    args = p.parse_args()

    env = load_env('production' if args.deploy else 'staging')
    build(env)
    if args.deploy:
        if not tree_is_promotable():
            sys.exit(1)
        if not run_static_checks():
            print("\n✗ Static checks failed. Fix the issues above, or use")
            print("  --deploy-draft to preview without the production gate.")
            sys.exit(1)
        deploy(prod=True)
    elif args.deploy_draft:
        url = deploy(prod=False)
        if url is not None:
            record_draft(url)
            check_served(url, env)
        if args.no_tests:
            print("\n  --no-tests: the E2E suite was SKIPPED for this draft.")
        elif url is None:
            # A failure, not a skip. Silently not running the tests is the
            # defect this exists to remove.
            print("\n✗ Could not read the draft URL from the netlify output,")
            print("  so the E2E suite did not run. Run it by hand:")
            print("    python3 run_tests.py staging <draft-url>")
            sys.exit(1)
        elif not run_e2e(url):
            sys.exit(1)


if __name__ == '__main__':
    main()
