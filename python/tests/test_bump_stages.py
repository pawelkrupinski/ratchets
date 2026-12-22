"""bin/ratchets-bump's parity stages: every parity row runs (rows, verdicts, updates), the failures of all of them are reported
together, `{expected}` and `{sample}` reach each one. Over the recording runner of test_bump. Names are placeholders."""
import unittest
from typing import Tuple

from ratchets import bump_table
from test_bump import FakeRunner, at, bump


STAGE_TABLE = "\n".join([
    "*\troot\t/work",
    "service-a\trepo\t/work/service-a", "service-a\tpin\tsubmodule vendor/ratchets", "service-a\tworktree\tcommand make-tree {tag}",
    "service-a\texpected\tparity/expected.tsv",
    "service-a\tparity\tparity rows --expected {expected}",
    "service-a\tparity\tparity verdicts --count {sample} --expected {expected}",
    "service-a\tparity\tparity updates --expected {expected}",
    "service-a\tcheck\trun gates",
])


class StagesTest(unittest.TestCase):
    """The three parity stages all run, and what they find is reported together."""

    def stages(self, **fail: Tuple[int, str]) -> Tuple[int, str, FakeRunner]:
        runner = at("v0.8.1", fail=dict(fail), pinning=("/work/service-a",))
        code, said = bump(runner, only=["service-a"], table_text=STAGE_TABLE)
        return code, said, runner

    def test_failures_in_two_stages_are_both_reported_and_the_exit_is_non_zero(self):
        code, said, runner = self.stages(**{"parity rows": (1, "parity rows: UNEXPLAINED a.tsv: + x\n"),
                                            "parity updates": (1, "parity updates: UNEXPLAINED b.tsv: + y\n")})
        self.assertEqual(code, 1, said)
        self.assertIn("2 of 3 steps failed", said)
        self.assertIn("UNEXPLAINED a.tsv: + x", said)
        self.assertIn("UNEXPLAINED b.tsv: + y", said)
        self.assertEqual(len(runner.ran_text("parity verdicts")), 1, "the passing middle stage ran too")
        self.assertEqual(runner.messages, [], "no commit")
        self.assertEqual(runner.ran_text("run gates"), [], "no checks after a difference")

    def test_an_all_green_run_exits_0_and_commits(self):
        code, said, runner = self.stages()
        self.assertEqual((code, len(runner.messages)), (0, 1), said)
        self.assertEqual(len(runner.ran_text("parity ")), 3)

    def test_a_stage_that_cannot_run_is_exit_2_with_its_reason_and_the_others_still_report(self):
        code, said, _ = self.stages(**{"parity verdicts": (2, "parity verdicts: main has 0 landed ranges\n")})
        self.assertEqual(code, 2, said)
        self.assertIn("could not tell", said)
        self.assertIn("0 landed ranges", said)
        code, said, _ = self.stages(**{"parity verdicts": (2, "no judge\n"), "parity rows": (1, "UNEXPLAINED q\n")})
        self.assertEqual(code, 1, "a difference beats could-not-tell")
        self.assertIn("UNEXPLAINED q", said)
        self.assertIn("no judge", said)

    def test_expected_and_the_sample_reach_every_stage(self):
        _, _, runner = self.stages()
        for stage in ("parity rows", "parity verdicts", "parity updates"):
            self.assertIn("--expected parity/expected.tsv", runner.ran_text(stage)[0])
        self.assertIn("--count 10 ", runner.ran_text("parity verdicts")[0])

    def test_a_row_using_expected_with_no_expected_row_is_refused(self):
        with self.assertRaises(ValueError):
            bump_table.parse_table(STAGE_TABLE.replace("service-a\texpected\tparity/expected.tsv\n", ""), "/h")
