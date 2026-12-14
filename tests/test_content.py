"""CH0122 (D5): what a public kit must not carry. Every text file in the kit is
read, the way a visitor to the public repo would read it.

1. Key-shaped strings, everywhere and with no exception: whole keys only, so the
   detection patterns in the adapter (its grep line, build.py's sb_secret_ check)
   do not match. gitleaks covers this across history and arrives as a pre-commit
   hook with the transition; this is the in-repo floor.
2. Names, kept as sha256 hashes of the lowercased word so the test does not print
   what it guards; a hit names the file and line, never the word. The hashes hide
   the words from a casual reader, not from anyone hashing a list of guesses: the
   protection is keeping them out (this test) and the history step at the flip.
   PRIVATE: a real user's name, one project's own data (its domain, product,
   database refs, site id) and the owner's name outside the author fields; held
   in every file. PROJECT: one project's industry and sibling product; held in
   the generic kit (plugin/, template/, copier.yml, README.md, docs/)."""
import hashlib
import re
import subprocess
import unicodedata
import unittest
from pathlib import Path

KIT = Path(__file__).resolve().parent.parent
SKIP_DIRS = {".git", ".venv", "__pycache__", "node_modules", ".pytest_cache"}

KEYS = [
    ("a Supabase secret key", r"sb_secret_[A-Za-z0-9_-]{20,}"),
    ("a JWT", r"eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"),
    ("a GitHub token", r"\bgh[pousr]_[A-Za-z0-9]{36}\b|\bgithub_pat_[A-Za-z0-9_]{50,}"),
    ("an AWS access key id", r"\bAKIA[0-9A-Z]{16}\b"),
    ("an Anthropic API key", r"sk-ant-[A-Za-z0-9_-]{20,}"),
    ("an OpenAI API key", r"\bsk-(?:proj-)?[A-Za-z0-9_-]{32,}"),
    ("a Supabase access token", r"\bsbp_[A-Za-z0-9]{32,}"),
    ("a Netlify token", r"\bnfp_[A-Za-z0-9]{32,}"),
    ("a Stripe live key", r"\b[sr]k_live_[A-Za-z0-9]{20,}"),
    ("a Slack token", r"\bxox[abprs]-[A-Za-z0-9-]{10,}"),
    ("a Google API key", r"\bAIza[0-9A-Za-z_-]{35}"),
    ("a database URL with a password", r"\b(?:postgres(?:ql)?|mysql|mongodb(?:\+srv)?)://[^\s:/@]+:[^\s@/]+@"),
    ("a private key", r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
]

# sha256(word)[:16], word lowercased; see the docstring.
# A word is found inside a longer token too (run together, plural, in a
# hyphenated or underscored name), after accents are folded. A value with
# structure (a UUID) is held whole: a short piece of one is guessable from its hash.
PRIVATE = {
    "bd84dc633654d437", "bffabedbbccd0167", "81409b5b6560dba8", "ec2272964b540541",
    "82e40c8fb88e4399", "cca457407f24b80c", "c5340262a4297f67",
}
PRIVATE_UUIDS = {"90c4bcf25b042d5d"}
PROJECT = {"0a2ad928707a5106", "046d9ee5f06b6774"}
GUARDED_LENGTHS = (5, 6, 7, 8, 20)      # the lengths of the guarded words
# The owner's GitHub handle: it is in the public repo's own address, so it is
# not private, though it contains a guarded word.
ALLOWED_TOKENS = {"afa74544d181422c"}
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
GENERIC = ("plugin/", "template/", "copier.yml", "README.md", "docs/")
# The author's name where a package or licence names its author, and nowhere else:
# (file, digest of the whole stripped line).
AUTHOR_LINES = {
    (".claude-plugin/marketplace.json", "c8c882bf49280ddb"),
    ("plugin/.claude-plugin/plugin.json", "c8c882bf49280ddb"),
    ("LICENSE", "aede339f286003e9"),
}


def kit_files(root=KIT):
    """What a public repo shows: git's tracked and new not-ignored files when the
    kit is a git work tree (never .venv or other ignored files), else every file
    outside SKIP_DIRS. A file with a NUL byte is binary and skipped; any other
    file is read even when it is not UTF-8."""
    r = subprocess.run(["git", "-C", str(root), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                       capture_output=True)
    if r.returncode == 0:
        rels = sorted({f for f in r.stdout.decode().split("\0") if f})
    else:
        rels = sorted(p.relative_to(root).as_posix() for p in root.rglob("*")
                      if p.is_file() and not SKIP_DIRS & set(p.relative_to(root).parts))
    for rel in rels:
        p = root / rel
        if not p.is_file():
            continue          # deleted in the work tree, or a broken link
        data = p.read_bytes()
        if b"\0" in data:
            continue          # binary: no text to read
        yield rel, data.decode("utf-8", errors="replace")


def digest(word):
    return hashlib.sha256(word.encode()).hexdigest()[:16]


def key_hits(files):
    return [f"{rel}:{n} holds {what}" for rel, text in files
            for n, line in enumerate(text.splitlines(), 1)
            for what, rx in KEYS if re.search(rx, line)]


def fold(line):
    return "".join(c for c in unicodedata.normalize("NFKD", line.lower()) if not unicodedata.combining(c))


def holds(line, held):
    if any(digest(u) in PRIVATE_UUIDS for u in UUID.findall(line.lower())):
        return True
    for token in re.findall(r"[a-z0-9]+", fold(line)):
        if digest(token) in ALLOWED_TOKENS:
            continue
        if any(digest(token[i:i + k]) in held
               for k in GUARDED_LENGTHS for i in range(len(token) - k + 1)):
            return True
    return False


def name_hits(files):
    out = []
    for rel, text in files:
        held = PRIVATE | (PROJECT if rel.startswith(GENERIC) else set())
        for n, line in enumerate(text.splitlines(), 1):
            if (rel, digest(line.strip())) in AUTHOR_LINES:
                continue
            if holds(line, held):
                out.append(f"{rel}:{n} holds a guarded name")
    return out


class Content(unittest.TestCase):
    def test_no_key_shaped_strings(self):
        self.assertEqual(key_hits(kit_files()), [])

    def test_no_guarded_names(self):
        self.assertEqual(name_hits(kit_files()), [])

    def test_each_check_finds_what_it_guards(self):
        # The detectors themselves, on planted lines (built here, so no real
        # key or name sits in this file).
        key = "sb_secret_" + "x" * 24
        self.assertEqual(key_hits([("a.py", f'K = "{key}"')]), ["a.py:1 holds a Supabase secret key"])
        jwt = ".".join("eyJ" + "a" * 12 for _ in range(3))
        self.assertEqual(key_hits([("a.py", jwt)]), ["a.py:1 holds a JWT"])
        self.assertEqual(key_hits([("a.md", "grep -E 'sk-ant-|eyJ[A-Za-z0-9_-]{20,}'")]), [])
        word = next(w for w in ("alpha", "beta") if digest(w) not in PRIVATE | PROJECT)
        self.assertEqual(name_hits([("a.md", word)]), [])
        PRIVATE.add(digest(word))
        PROJECT.add(digest("gamma"))
        try:
            self.assertEqual(name_hits([("tests/x.md", f"a {word.upper()}, here")]), ["tests/x.md:1 holds a guarded name"])
            for form in (f"Run{word}together", f"{word}s", f"x_{word}_y", word[0] + "\u0301" + word[1:]):
                self.assertEqual(name_hits([("tests/x.md", form)]), ["tests/x.md:1 holds a guarded name"], form)
            self.assertEqual(name_hits([("tests/x.md", "gamma")]), [])          # project words: kit only
            self.assertEqual(name_hits([("plugin/x.md", "gamma")]), ["plugin/x.md:1 holds a guarded name"])
        finally:
            PRIVATE.discard(digest(word))
            PROJECT.discard(digest("gamma"))

    def test_a_uuid_is_held_whole_and_the_handle_is_allowed(self):
        u = "12345678-1234-1234-1234-123456789abc"
        PRIVATE_UUIDS.add(digest(u))
        try:
            self.assertEqual(name_hits([("tests/x.toml", f'id = "{u.upper()}"')]), ["tests/x.toml:1 holds a guarded name"])
            self.assertEqual(name_hits([("tests/x.toml", 'id = "12345678"')]), [])
        finally:
            PRIVATE_UUIDS.discard(digest(u))
        handle = next(l.split('"')[3] for l in (KIT / ".claude-plugin" / "marketplace.json").read_text().splitlines()
                      if '"name"' in l)
        self.assertEqual(name_hits([("README.md", f"github.com/{handle.split('-')[0]}/sdlc-kit")]), [])

    def test_the_scan_reads_what_git_publishes(self):
        files = dict(kit_files())
        self.assertIn("tests/test_content.py", files)
        self.assertFalse([f for f in files if f.startswith(".venv/") or "/__pycache__/" in f])

    def test_the_author_line_is_exempt_only_where_it_belongs(self):
        # The real author line, read from plugin.json, so this file names nobody.
        text = (KIT / "plugin" / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8")
        line = next(l for l in text.splitlines() if (("plugin/.claude-plugin/plugin.json", digest(l.strip()))
                                                     in AUTHOR_LINES))
        self.assertEqual(name_hits([("plugin/.claude-plugin/plugin.json", line)]), [])
        self.assertEqual(name_hits([("plugin/engine/x.py", line)]), ["plugin/engine/x.py:1 holds a guarded name"])


if __name__ == "__main__":
    unittest.main()
