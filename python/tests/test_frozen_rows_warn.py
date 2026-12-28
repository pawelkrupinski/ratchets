#!/usr/bin/env python3
"""frozen_rows_warn.py: the readings on literal rows, and the command black-box over a scratch repository's range (it warns and exits 0;
unreadable or empty baselines are exit 2, nothing checked)."""
from __future__ import annotations

import unittest
from typing import Sequence, Tuple

from scratch_git import ScratchRepositoryCase  # noqa: E402
from ratchets import frozen_rows_warn as warn

A, B = "api/src/A.scala", "api/src/B.scala"
COMPLEXITY = "quality/baselines/complexity.tsv"
DUPLICATION = "quality/baselines/duplication.tsv"
EXEMPT = "quality/baselines/exceptions.tsv"


def complexity(a: int, b: int) -> str:
    return f"limit\tcognitive\t15\ncognitive\t{A}:A.f\t{a}\ncognitive\t{B}:B.g\t{b}\n"


class ReadingsTest(unittest.TestCase):
    def test_frozen_rows_are_numeric_non_limit_three_cell_rows(self):
        text = "# note\nlimit\tcognitive\t15\ncognitive\tk\t20\ncognitive\tdecimal\t2.5\ncognitive\tk\twhy\textra\nskip\tk\t3\n"
        self.assertEqual({("c", "cognitive", "k"): 20.0}, warn.frozen_rows("c", text, True, ["skip"]))
        self.assertEqual({("c", "cognitive", "k"): 20.0, ("c", "cognitive", "decimal"): 2.5, ("c", "skip", "k"): 3.0},
                         warn.frozen_rows("c", text, False, []))

    def test_a_touched_files_unfallen_row_is_held_and_a_fallen_fresh_or_untouched_one_is_not(self):
        before = {("c", "k", f"{A}:a"): 20.0, ("c", "k", f"{A}:fall"): 20.0, ("c", "k", f"{B}:b"): 20.0}
        after = {("c", "k", f"{A}:a"): 20.0, ("c", "k", f"{A}:fall"): 12.0, ("c", "k", f"{B}:b"): 20.0, ("c", "k", f"{A}:new"): 30.0}
        self.assertEqual([(A, "c k", f"{A}:a")], [(h.path, h.metric, h.key) for h in warn.not_fallen(before, after, {A})])

    def test_a_clone_row_names_every_file_a_class_row_none_and_an_empty_label_prints_the_kind(self):
        rows = {("", "copies", f"{A}|{B}"): 2.0, ("", "fanout", "services.Hub"): 12.0}
        self.assertEqual([(A, "copies"), (B, "copies")], [(h.path, h.metric) for h in warn.not_fallen(rows, rows, {A, B, "Hub.scala"})])

    def test_the_report_counts_rows_per_file_and_metric_and_ends_the_first_line_with_the_advice(self):
        held = [warn.Held(A, "c k", "1"), warn.Held(A, "c k", "2"), warn.Held(B, "d j", B)]
        text = warn.report(held, "do X")
        self.assertIn("3 frozen ratchet row(s) in 2 file(s) this push touches did not fall (do X):", text)
        self.assertIn(f"{A}: c k x2", text)
        self.assertEqual("", warn.report([]))

    def test_the_report_shows_fifteen_files_and_counts_the_rest(self):
        text = warn.report([warn.Held(f"f{n:02}", "m", "k") for n in range(17)])
        self.assertIn("... and 2 more file(s)", text)


class CommandTest(ScratchRepositoryCase):
    def setUp(self):
        super().setUp()
        self.base = self.commit({COMPLEXITY: complexity(20, 30), A: "a", B: "b", EXEMPT: f"cognitive\t{A}:A.f\t20\n"}, "base")

    def warn_over(self, *ranges: str, extra: Sequence[str] = ("--baseline", "quality/baselines/*.tsv", "--exclude", "exceptions.tsv")) -> Tuple[int, str]:
        args = [a for r in ranges for a in ("--range", r)]
        return self.run_module("frozen_rows_warn", "--root", self.repo, *extra, *args)

    def test_a_touched_file_whose_row_did_not_fall_is_named_and_an_untouched_one_is_not(self):
        head = self.commit({A: "a changed"}, "touch A")
        code, out = self.warn_over(f"{self.base}..{head}")
        self.assertEqual(0, code, out)
        self.assertIn("WARN frozen-rows: 1 frozen ratchet row(s) in 1 file(s)", out)
        self.assertIn(f"{A}: complexity.tsv cognitive x1", out)
        self.assertNotIn(B, out)

    def test_a_row_that_fell_or_went_is_not_named_and_one_that_rose_is(self):
        fell = self.commit({A: "a changed", COMPLEXITY: complexity(18, 30)}, "fall")
        self.assertEqual((0, ""), self.warn_over(f"{self.base}..{fell}"))
        gone = self.commit({A: "a again", COMPLEXITY: f"limit\tcognitive\t15\ncognitive\t{B}:B.g\t30\n"}, "gone")
        self.assertEqual((0, ""), self.warn_over(f"{fell}..{gone}"))
        rose = self.commit({B: "b changed", COMPLEXITY: f"limit\tcognitive\t15\ncognitive\t{B}:B.g\t31\n"}, "rise")
        self.assertIn(f"{B}: complexity.tsv cognitive x1", self.warn_over(f"{gone}..{rose}")[1])

    def test_an_excluded_table_is_no_frozen_row_and_without_the_exclusion_it_is(self):
        head = self.commit({A: "a changed", COMPLEXITY: "limit\tcognitive\t15\n"}, "touch A")
        self.assertEqual((0, ""), self.warn_over(f"{self.base}..{head}"))
        self.assertIn("exceptions.tsv", self.warn_over(f"{self.base}..{head}", extra=("--baseline", "quality/baselines/*.tsv"))[1])

    def test_a_label_replaces_the_file_name_and_an_empty_label_prints_the_bare_kind(self):
        head = self.commit({A: "a changed"}, "touch A")
        self.assertIn(f"{A}: scala cognitive x1", self.warn_over(f"{self.base}..{head}", extra=("--baseline", f"scala={COMPLEXITY}"))[1])
        self.assertIn(f"{A}: cognitive x1", self.warn_over(f"{self.base}..{head}", extra=("--baseline", f"={COMPLEXITY}"))[1])

    def test_a_clone_row_names_each_file_of_its_set(self):
        base = self.commit({DUPLICATION: f"limit\tcopies\t0\ncopies\t{A}|{B}\t2\n"}, "clones")
        head = self.commit({A: "a changed", B: "b changed"}, "touch both")
        out = self.warn_over(f"{base}..{head}", extra=("--baseline", "quality/baselines/*.tsv", "--exclude", "exceptions.tsv"))[1]
        self.assertIn(f"{A}: complexity.tsv cognitive x1, duplication.tsv copies x1", out)
        self.assertIn(f"{B}: complexity.tsv cognitive x1, duplication.tsv copies x1", out)

    def test_a_decimal_value_counts_only_with_any_number_and_an_excluded_kind_never(self):
        base = self.commit({DUPLICATION: f"ratio\t{A}\t1.5\n", "x": "x"}, "decimal")
        head = self.commit({A: "a changed"}, "touch A")
        self.assertNotIn("ratio", self.warn_over(f"{base}..{head}")[1])
        self.assertIn("duplication.tsv ratio x1", self.warn_over(f"{base}..{head}", extra=("--baseline", "quality/baselines/*.tsv", "--any-number"))[1])
        self.assertNotIn("ratio", self.warn_over(f"{base}..{head}", extra=("--baseline", "quality/baselines/*.tsv", "--any-number", "--exclude-kind", "ratio"))[1])

    def test_no_range_is_silent_and_exits_0(self):
        self.assertEqual((0, ""), self.warn_over())

    def test_an_unreadable_range_says_nothing_was_checked_and_exits_with_the_unreadable_exit(self):
        code, out = self.warn_over("nosuchref..HEAD")
        self.assertEqual((2, True), (code, "nothing was checked" in out))
        self.assertEqual(0, self.warn_over("nosuchref..HEAD", extra=("--baseline", COMPLEXITY, "--unreadable-exit", "0"))[0])

    def test_baselines_that_match_nothing_are_the_vacuity_floor_not_all_clear(self):
        head = self.commit({A: "a changed"}, "touch A")
        code, out = self.warn_over(f"{self.base}..{head}", extra=("--baseline", "nowhere/*.tsv"))
        self.assertEqual((2, True), (code, "0 frozen row(s)" in out and "nothing was checked" in out))


if __name__ == "__main__":
    unittest.main()
