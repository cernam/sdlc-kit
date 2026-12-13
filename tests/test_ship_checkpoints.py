"""ship.py refuses a plan without a real CHECKPOINTS block (CH0116-TOOL-2612111131, D5 c).

Each case writes a plan into the fixture project and runs ship.py. A refusal comes
from the plan read, before any write; a plan that passes it reaches the next check
(the fixture has no [backlog] keys, so that one refuses plainly), which shows the
block was accepted."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

KIT = Path(__file__).resolve().parent.parent
ENGINE = KIT / "plugin" / "engine"
sys.path.insert(0, str(KIT / "tests"))
from fixture import make_project, git  # noqa: E402

LEAD = "CH0001-TOOL-2612101300"
PASSED_THE_PLAN = "needs [backlog] tool and shipped_anchor"
GOOD = ("    CHECKPOINTS\n"
        "      DEPLOY_CHECKLIST.md:3   test - none\n        \"The step 5 words\"\n"
        "      DEPLOY_CHECKLIST.md:4   security - none\n        \"The   step  9b words\"\n"   # spacing evened out
        "      DEPLOY_CHECKLIST.md:5   accessibility - none\n        \"The step 10 words\"\n")


class ShipCheckpoints(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.root = make_project(self._t.name)

    def tearDown(self):
        self._t.cleanup()

    def ship(self, block):
        plans = self.root / "docs" / "plans"
        plans.mkdir(parents=True, exist_ok=True)
        head = "" if block is None else f"## CHECKPOINTS\n\n{block}\n"
        (plans / f"ticket-{LEAD}-plan.md").write_text(
            f"# {LEAD}\n\n{head}## Commit subject\n\n{LEAD} a change\n\n"
            f"## Shipped rows\n\n- {LEAD} | a change\n\n## Follow-ups\n\nnone\n")
        r = subprocess.run([sys.executable, str(ENGINE / "ship.py"), LEAD],
                           cwd=self.root, capture_output=True, text=True)
        return r.returncode, r.stdout + r.stderr

    def refused(self, block, words):
        code, out = self.ship(block)
        self.assertEqual(code, 1, out)
        self.assertIn(words, out)
        self.assertNotIn(PASSED_THE_PLAN, out)
        # nothing written: only the plan itself is new
        self.assertEqual(git(self.root, "status", "--porcelain").split(), ["??", "docs/"])

    def test_a_real_block_passes_the_plan_read(self):
        code, out = self.ship(GOOD)
        self.assertIn(PASSED_THE_PLAN, out)

    def test_no_heading_is_refused(self):
        self.refused(None, "has no CHECKPOINTS block under '## CHECKPOINTS'")

    def test_an_empty_heading_is_refused(self):
        self.refused("", "has no CHECKPOINTS block under '## CHECKPOINTS'")

    def test_a_heading_without_the_block_line_is_refused(self):
        self.refused(GOOD.replace("    CHECKPOINTS\n", "    (decisions)\n"), "holds no 'CHECKPOINTS' block line")

    def test_fewer_than_three_references_is_refused(self):
        two = "".join(GOOD.splitlines(True)[:5])
        self.refused(two, "has 2 '<path>:<line>' line(s); it needs at least 3")

    def test_a_reference_with_no_quote_is_refused(self):
        self.refused(GOOD.replace('        "The step 10 words"\n', "        no quote here\n"),
                     "cites DEPLOY_CHECKLIST.md:5 with no quoted sentence")

    def test_a_quote_not_in_its_file_is_refused(self):
        self.refused(GOOD.replace("The step 5 words", "The step 5 wording, from memory"),
                     "quotes DEPLOY_CHECKLIST.md:3 as 'The step 5 wording, from memory', which is not in")

    def test_a_line_past_the_end_is_refused(self):
        self.refused(GOOD.replace("DEPLOY_CHECKLIST.md:3 ", "DEPLOY_CHECKLIST.md:9999 "),
                     "cites DEPLOY_CHECKLIST.md:9999; DEPLOY_CHECKLIST.md has")

    def test_a_missing_file_and_a_file_outside_the_project_are_refused(self):
        self.refused(GOOD.replace("DEPLOY_CHECKLIST.md:3 ", "NOPE.md:3 "),
                     "cites NOPE.md:3, which is not a file in this project")
        # CH0120 (#37): real files outside, so only the containment check can refuse them
        outside = Path(self._t.name) / "outside.md"
        outside.write_text("The step 5 words\n")
        self.refused(GOOD.replace("DEPLOY_CHECKLIST.md:3 ", "../outside.md:1 "),
                     "cites ../outside.md:1, which is not a file in this project")
        (self.root / "docs").mkdir(exist_ok=True)
        (self.root / "docs" / "link.md").symlink_to(outside)
        self.refused(GOOD.replace("DEPLOY_CHECKLIST.md:3 ", "docs/link.md:1 "),
                     "cites docs/link.md:1, which is not a file in this project")

    # CH0120-TOOL-2612121311 (#35): the stricter reading
    def test_a_reference_without_its_own_quote_does_not_borrow_the_next(self):
        no_own = GOOD.replace('        "The step 5 words"\n', "")
        self.refused(no_own, "cites DEPLOY_CHECKLIST.md:3 with no quoted sentence on the lines below it")

    def test_a_quote_mark_on_the_reference_line_is_not_its_quote(self):
        code, out = self.ship(GOOD.replace("test - none", 'test - yes, replaces a "select"'))
        self.assertIn(PASSED_THE_PLAN, out)

    def test_three_identical_references_are_refused(self):
        same = ("    CHECKPOINTS\n" + "      DEPLOY_CHECKLIST.md:3   a decision\n        \"The step 5 words\"\n" * 3)
        self.refused(same, "has 3 '<path>:<line>' lines but only 1 different one(s); it needs at least 3 different")

    def test_a_repeated_reference_beyond_three_distinct_ones_passes(self):
        code, out = self.ship(GOOD + '      DEPLOY_CHECKLIST.md:4   a second decision\n        "The step 9b words"\n')
        self.assertIn(PASSED_THE_PLAN, out)

    def test_a_quote_far_from_its_line_is_refused_with_the_line_it_is_at(self):
        far = GOOD.replace("DEPLOY_CHECKLIST.md:3 ", "DEPLOY_CHECKLIST.md:9 ")
        self.refused(far, "found at line 3, more than 2 lines from 9: cite line 3")

    def test_a_quote_three_lines_away_is_refused(self):
        # CH0120 review: the window's edge, distance 3 (quote at line 3, cited at 6)
        self.refused(GOOD.replace("DEPLOY_CHECKLIST.md:3 ", "DEPLOY_CHECKLIST.md:6 "),
                     "found at line 3, more than 2 lines from 6: cite line 3")

    def test_a_quote_three_lines_below_its_reference_is_not_read(self):
        far_below = GOOD.replace('        "The step 5 words"\n', '        note one\n        note two\n        "The step 5 words"\n')
        self.refused(far_below, "cites DEPLOY_CHECKLIST.md:3 with no quoted sentence on the lines below it")

    def test_a_phrase_that_repeats_is_found_at_the_line_cited(self):
        # CH0120 review finding 1: overlapping occurrences must all count as starts
        (self.root / "docs").mkdir(exist_ok=True)
        (self.root / "docs" / "rep.md").write_text("a\nb\nc\nd\nthe same phrase\ne\nthe same phrase\nf\n")
        block = GOOD.replace('DEPLOY_CHECKLIST.md:3   test - none\n        "The step 5 words"',
                             'docs/rep.md:3   test - none\n        "the same phrase"')   # line 5 is in reach, 7 is not
        code, out = self.ship(block)
        self.assertIn(PASSED_THE_PLAN, out)

    def test_a_quote_wrapped_over_four_file_lines_is_found(self):
        (self.root / "docs").mkdir(exist_ok=True)
        (self.root / "docs" / "wrap.md").write_text("one\ntwo\nthree\nfour\nfive\n")
        block = GOOD.replace('DEPLOY_CHECKLIST.md:3   test - none\n        "The step 5 words"',
                             'docs/wrap.md:1   test - none\n        "one two three four"')
        code, out = self.ship(block)
        self.assertIn(PASSED_THE_PLAN, out)

    def test_a_quote_within_two_lines_passes(self):
        code, out = self.ship(GOOD.replace("DEPLOY_CHECKLIST.md:3 ", "DEPLOY_CHECKLIST.md:1 "))   # quote at 3
        self.assertIn(PASSED_THE_PLAN, out)


if __name__ == "__main__":
    unittest.main()
