"""The API guard: a changed or removed public line needs an announced break; an added one needs nothing."""
from __future__ import annotations

import unittest
from typing import Dict, List, Optional

from ratchets import api_guard, tool_git
from ratchets.seams.tool_files import Files, LocalDisk

from scratch_git import ROOT

LIBRARY = Files(LocalDisk(), ROOT)

OLD_JUDGE = "py gate_run.judge(spec, rows, scanned: 'int', command, ranges, checkout)"
NEW_JUDGE = "py gate_run.judge(spec, rows, scanned: 'Mapping[str, int]', command, ranges, checkout)"


def changelog(*sections: str) -> str:
    return "## Changelog\n\n" + "\n".join(sections)


V060 = "### v0.6.0\n\n- the design gate.\n"
V061 = "### v0.6.1\n\n- compiles under -Werror again.\n"
V070 = "### v0.7.0\n\n- BREAKING: gate_run.judge takes `scanned` as a mapping.\n"
V070_UNNAMED = "### v0.7.0\n\n- gate_run.judge changed.\n"


def files_of(snapshot: str, log: str) -> Dict[str, str]:
    return {api_guard.SNAPSHOT: snapshot, api_guard.CHANGELOG: log}


class VerdictTest(unittest.TestCase):
    def judge(self, base_snapshot: str, base_log: str, head_snapshot: str, head_log: str, tree: Optional[str] = None) -> List[str]:
        return api_guard.verdict(files_of(base_snapshot, base_log), files_of(head_snapshot, head_log),
                                 head_snapshot if tree is None else tree)

    def test_the_replayed_judge_change_under_a_patch_release_is_refused(self):
        problems = self.judge(OLD_JUDGE + "\n", changelog(V060), NEW_JUDGE + "\n", changelog(V061, V060))
        self.assertEqual(1, len(problems))
        self.assertIn(OLD_JUDGE, problems[0])
        self.assertIn("does not move the breaking part", problems[0])

    def test_the_same_change_under_a_minor_without_a_breaking_line_is_refused(self):
        problems = self.judge(OLD_JUDGE + "\n", changelog(V060), NEW_JUDGE + "\n", changelog(V070_UNNAMED, V060))
        self.assertIn("no line starting `BREAKING:`", problems[0])

    def test_the_same_change_announced_holds(self):
        self.assertEqual([], self.judge(OLD_JUDGE + "\n", changelog(V060), NEW_JUDGE + "\n", changelog(V070, V060)))

    def test_a_removed_line_is_a_break(self):
        self.assertEqual(1, len(self.judge(OLD_JUDGE + "\n", changelog(V060), "", changelog(V061, V060))))

    def test_an_added_line_needs_no_announcement(self):
        added = OLD_JUDGE + "\npy gate_run.extra()\n"
        self.assertEqual([], self.judge(OLD_JUDGE + "\n", changelog(V060), added, changelog(V061, V060)))

    def test_a_stale_snapshot_is_refused(self):
        problems = self.judge(OLD_JUDGE + "\n", changelog(V060), OLD_JUDGE + "\n", changelog(V060), tree=NEW_JUDGE + "\n")
        self.assertIn("run `python3 -m ratchets.api_guard update`", problems[0])

    def test_a_base_before_the_guard_has_nothing_to_compare(self):
        self.assertEqual([], api_guard.verdict(files_of("", changelog(V060)), files_of(NEW_JUDGE + "\n", changelog(V060)), NEW_JUDGE + "\n"))

    def test_from_one_point_oh_the_major_must_move(self):
        one = "### v1.2.0\n\n- x.\n"
        minor = "### v1.3.0\n\n- BREAKING: x.\n"
        major = "### v2.0.0\n\n- BREAKING: x.\n"
        self.assertIsNotNone(api_guard.announced(changelog(one), changelog(minor, one)))
        self.assertIsNone(api_guard.announced(changelog(one), changelog(major, one)))

    def test_no_changelog_heading_could_not_be_measured(self):
        with self.assertRaises(api_guard.CouldNotMeasure):
            api_guard.announced("no headings", changelog(V060))


class TreeTest(unittest.TestCase):
    def test_the_library_snapshot_names_judge_and_the_jvm_entry_points(self):
        text = api_guard.measured(LIBRARY)
        self.assertIn("py gate_run.judge(", text)
        self.assertRegex(text, r"(?m)^jvm ratchets\.quality\.QualityReport\.main .*--root")

    def test_the_checked_in_snapshot_is_the_tree(self):
        self.assertEqual(LIBRARY.read_text(api_guard.SNAPSHOT), api_guard.measured(LIBRARY))

    def test_check_without_a_snapshot_could_not_measure(self):
        files = Files.in_memory()
        files.write_text(api_guard.CHANGELOG, changelog(V060))
        with self.assertRaises(api_guard.CouldNotMeasure):
            api_guard.run("check", None, files, tool_git.InMemoryGitRepo())


if __name__ == "__main__":
    unittest.main()
