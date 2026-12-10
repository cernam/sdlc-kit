"""The fixture goldens (CH0108 D19): an engine change that alters what the
owner sees fails here before it ships. To change a golden on purpose:
uv run python -m tests.update_goldens, and put its diff in the handoff."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from goldens import GOLDEN, GOLDENS  # noqa: E402


class Goldens(unittest.TestCase):
    def test_each_fixture_golden_matches(self):
        for name, make in GOLDENS.items():
            with self.subTest(name):
                self.assertEqual(make(), (GOLDEN / name).read_text(),
                                 f"{name} changed; if on purpose: uv run python -m tests.update_goldens")


if __name__ == "__main__":
    unittest.main()
