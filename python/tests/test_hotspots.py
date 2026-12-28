#!/usr/bin/env python3
"""hotspots.py: the readings on literal text (files.tsv, git's numstat log) and the command black-box, on a repository git makes
(each case is a scratch history whose churn and co-changes are known)."""
from __future__ import annotations

import os
import unittest
from typing import Tuple

from scratch_git import ScratchRepositoryCase  # noqa: E402
from ratchets import hotspots

FILES = "a/One.scala\t100\t10\nb/Two.scala\t50\t4\nc/Three.scala\t20\t0\n"
A, B, C = "a/One.scala", "b/Two.scala", "c/Three.scala"


class ReadFilesTest(unittest.TestCase):
    def test_rows_are_path_lines_cognitive_and_blank_and_comment_lines_are_skipped(self):
        self.assertEqual({A: (100, 10), B: (50, 4)}, hotspots.read_files("# note\n\na/One.scala\t100\t10\nb/Two.scala\t50\t4\n", "f", 1))

    def test_a_malformed_row_is_refused_with_its_line(self):
        with self.assertRaisesRegex(ValueError, r"f:2: not path<TAB>lines<TAB>cognitive: b/Two.scala\t5"):
            hotspots.read_files("a/One.scala\t1\t1\nb/Two.scala\t5\n", "f", 1)

    def test_fewer_sources_than_the_floor_is_refused(self):
        with self.assertRaisesRegex(ValueError, "holds 3 sources, fewer than 4"):
            hotspots.read_files(FILES, "f", 4)


class ReadingsTest(unittest.TestCase):
    files = hotspots.read_files(FILES, "f", 1)

    def test_a_path_outside_the_files_is_not_counted_and_a_commit_of_none_is_dropped(self):
        log = "\x00\n3\t1\ta/One.scala\n9\t9\tdocs/readme.md\n\x00\n5\t5\tdocs/readme.md\n"
        self.assertEqual([{A: 4}], hotspots.commits_of(log, self.files))

    def test_the_score_is_churn_over_lines_times_cognitive_highest_first(self):
        rows = hotspots.hotspots(self.files, [{A: 20, B: 10}, {A: 10}])
        self.assertEqual([(A, 30 / 100 * 10, 30, 100, 10), (B, 10 / 50 * 4, 10, 50, 4)], rows)

    def test_a_source_with_no_churn_or_no_lines_is_not_ranked(self):
        self.assertEqual([], hotspots.hotspots({A: (0, 5), B: (50, 4)}, [{A: 3}]))

    def test_pairs_in_different_directories_count_and_the_same_directory_does_not(self):
        commits = [{A: 1, B: 1}] * 2 + [{A: 1, "a/Other.scala": 1}] * 3
        self.assertEqual([(A, B, 2, 100.0 * 2 / ((5 + 2) / 2))], hotspots.coupling(commits, 2, 40))

    def test_a_commit_over_the_size_cap_is_left_out_of_the_coupling(self):
        self.assertEqual([], hotspots.coupling([{A: 1, B: 1, C: 1}] * 5, 1, 2))


class CommandTest(ScratchRepositoryCase):
    def history(self) -> str:
        self.write("files.tsv", FILES)
        for n in range(3):
            self.commit({A: f"one {n}\n", B: f"two {n}\n", "docs/readme.md": f"{n}\n"}, f"c{n}")
        return os.path.join(self.repo, "files.tsv")

    def run_hotspots(self, *argv: str) -> Tuple[int, str]:
        return self.run_module("hotspots", "--root", self.repo, *argv)

    def test_the_report_ranks_the_churned_source_and_names_the_co_changed_pair(self):
        code, out = self.run_hotspots("--files", self.history(), "--min-shared", "3")
        self.assertEqual(0, code, out)
        self.assertIn("## Hotspots (since 90 days ago: 3 commits, 3 sources)", out)
        self.assertIn(f"| 1 | `{A}` |", out)
        self.assertIn(f"| 1 | `{A}` | `{B}` | 3 | 100% |", out)

    def test_a_pathspec_that_matches_no_source_could_not_measure(self):
        code, out = self.run_hotspots("--files", self.history(), "--pathspec", "nowhere")
        self.assertEqual(2, code)
        self.assertIn("could not measure: no commit since '90 days ago' reachable from HEAD changed a source", out)

    def test_a_files_table_under_the_floor_could_not_measure(self):
        code, out = self.run_hotspots("--files", self.history(), "--min-sources", "9")
        self.assertEqual((2, True), (code, "fewer than 9" in out))

    def test_a_missing_files_table_could_not_measure(self):
        self.history()
        code, out = self.run_hotspots("--files", os.path.join(self.repo, "absent.tsv"))
        self.assertEqual((2, True), (code, "could not measure" in out))

    def test_no_pair_sharing_enough_commits_is_said_in_the_table(self):
        code, out = self.run_hotspots("--files", self.history(), "--min-shared", "9")
        self.assertEqual((0, True), (code, "no pair shares 9 commits" in out))


if __name__ == "__main__":
    unittest.main()
