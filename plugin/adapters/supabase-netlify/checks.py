"""
Supabase + Netlify SPA adapter: static checks 4, 5, 8 and 9 (CH0108 D1, D6).

Copied from the first project's tools/static_checks.py at 2f6513e; the function
bodies are unchanged except check 9's message, which names [checks] source_file. Turned on by sdlc.toml [project] adapter = "supabase-netlify".
check_staging_guards needs check_staging_guards.py beside this file (P1 step 9).
"""
import os
import re
import subprocess
import sys

# sdlc-kit (CH0108 D6): the runner in plugin/engine/static_checks.py binds
# these before calling a check, so each check's body is the original's:
# issues and warnings are the runner's own lists, ROOT the project, APP its
# source file (sdlc.toml [checks] source_file).
issues = []
warnings = []
ROOT = ""
APP = ""


# CH0087-OPS-2611180920: build.py writes the Supabase URL and key into the page for the
# environment it builds. A URL or key in the source would undo that.
ENV_IN_SOURCE = re.compile(r"https://[a-z0-9]+\.supabase\.co"
                           r"|sb_(?:publishable|secret)_[A-Za-z0-9_]+"
                           r"|eyJ[A-Za-z0-9_-]{10,}\.eyJ")


def check_no_env_in_source(src):
    hits = sorted({m.group(0)[:24] for m in ENV_IN_SOURCE.finditer(src)})
    if hits:
        issues.append(os.path.relpath(APP, ROOT) + " holds a Supabase URL or key (" + ", ".join(hits)
                      + "...). build.py writes them into the page; take it out of the source.")


def check_undeclared_props(src):
    """
    Heuristic for the 'accountPending is not defined' class:
    For each function Component({ props }) { ... }, find identifiers used in JSX
    that look like props but aren't destructured. This is a heuristic, not a
    full parser, so it only flags a curated set of known prop-like names.
    """
    # Find all component definitions and their destructured props
    comp_pattern = re.compile(r"function ([A-Z]\w+)\(\{([^}]*)\}\)", re.DOTALL)
    comps = []
    for m in comp_pattern.finditer(src):
        name = m.group(1)
        props = [p.strip() for p in m.group(2).split(",") if p.strip()]
        comps.append((name, props, m.start()))

    # For a known set of prop names that have caused bugs, check usage vs declaration.
    # (Kept conservative to avoid false positives from local vars.)
    # This is a light tripwire, not exhaustive analysis.
    pass  # Intentionally light — the smoke test is the real coverage for this class.


def check_syntax(src):
    """Use node + @babel/core to confirm the JSX compiles."""
    node_script = """
    try {
      const babel = require('@babel/core');
      const fs = require('fs');
      const src = fs.readFileSync(process.argv[1], 'utf8');
      babel.transformSync(src, { presets: ['@babel/preset-react'] });
      console.log('SYNTAX_OK');
    } catch (e) {
      console.log('SYNTAX_ERROR: ' + e.message.split('\\n')[0]);
    }
    """
    try:
        result = subprocess.run(
            ["node", "-e", node_script, APP],
            capture_output=True, text=True, cwd=ROOT, timeout=30,
        )
        out = result.stdout.strip()
        if "SYNTAX_ERROR" in out:
            issues.append(out.replace("SYNTAX_OK", ""))
        elif "SYNTAX_OK" not in out:
            warnings.append("Could not run Babel syntax check (node/@babel/core not available). "
                            "Skipping — install with: npm install @babel/core @babel/preset-react")
    except (FileNotFoundError, subprocess.TimeoutExpired):
        warnings.append("node not available — skipped JSX syntax check.")


def check_staging_guards(_src):
    """Staging-only SQL carries the staging guard, via
    tools/check_staging_guards.py (CH0060).

    A written STAGING ONLY warning did not stop the paging fixture's user
    being created in the production project (EN0043, 30 Oct). Every
    staging-only script now opens with a guard that raises unless
    app_settings.environment is 'staging', and checks it again inside each
    write; this keeps the next seed from shipping without them.

    BLOCKING, and it fails closed: unlike the report-only checks above, a
    safety gate that cannot run is a failure, not a warning.
    """
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import check_staging_guards as sg
        blocking, note = sg.gate_report()
    except Exception as e:
        issues.append(f"staging-guard check could not run ({type(e).__name__}: {e}). "
                      f"See tools/check_staging_guards.py.")
        return
    for b in blocking:
        issues.append(b)
    if note:
        warnings.append(note)


# name -> check, in the order the first project ran them
CHECKS = {
    "no-env-in-source": check_no_env_in_source,     # check 9
    "undeclared-props": check_undeclared_props,     # check 4
    "syntax": check_syntax,                         # check 5
    "staging-guards": check_staging_guards,         # check 8
}
