"""Both CLAUDE.md examples of the CHECKPOINTS block parse with the ship's own
parser: every reference has its quote (CH0120-TOOL-2612121311, kit #35; lesson:
run a new check against the project's own documented examples). The template's
example and Smart CRM's (tests/reference/smart-crm.checkpoints-example.md, the
block from Smart CRM's CLAUDE.md as CH0120 leaves it)."""
import re
import sys
import unittest
from pathlib import Path

KIT = Path(__file__).resolve().parent.parent


def parser():
    # ship.py loads sdlc.toml at import; take the function's source alone
    src = (KIT / "plugin" / "engine" / "ship.py").read_text()
    start = src.index("CHECKPOINT_REF = re.compile")
    end = src.index("def _even(")
    ns = {"re": re}
    exec(src[start:end], ns)
    return ns["parse_checkpoints"]


def example(path):
    text = path.read_text()
    m = re.search(r"^    CHECKPOINTS\n((?:      .*\n|                .*\n)+)", text, re.M)
    assert m, f"no CHECKPOINTS example in {path}"
    return "    CHECKPOINTS\n" + m.group(1)


class Examples(unittest.TestCase):
    def check(self, path):
        refs = parser()(example(path))
        self.assertGreaterEqual(len({(p, n) for p, n, _ in refs}), 3, path)
        missing = [f"{p}:{n}" for p, n, q in refs if q is None]
        self.assertEqual(missing, [], f"{path}: references with no quote below them")

    def test_the_template_example_quotes_every_reference(self):
        self.check(KIT / "template" / "CLAUDE.kit.md.jinja")

    def test_smart_crm_example_quotes_every_reference(self):
        self.check(KIT / "tests" / "reference" / "smart-crm.checkpoints-example.md")


if __name__ == "__main__":
    unittest.main()
