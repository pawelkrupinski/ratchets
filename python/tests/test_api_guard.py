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


OLD_HEADER = "jvm ratchets.bytecode.Coupling.BaselineHeader: Seq[String]"
OLD_SEAMS = "jvm ratchets.bytecode.ExemptionSlack.controllerSeams(interpreter: Seq[Compiled]): Seq[Seam]"
OLD_REQUIRED = "jvm ratchets.bytecode.ExemptionSlack.required(controller: Boolean, seams: Seq[Seam]): Map[String, String]"
MOVED = "jvm ratchets.bytecode.CouplingBaseline.BaselineHeader: Seq[String]\njvm ratchets.bytecode.ControllerSeams.required(seams: Seq[Seam]): Map[String, String]\n"
V300_UNRELATED = "### v0.30.0\n\n- BREAKING: the Families main is now FamiliesRun.\n"
V300_NAMED = V300_UNRELATED + "- BREAKING: `Coupling.BaselineHeader` moved to `CouplingBaseline`, `ExemptionSlack.controllerSeams` and `required` to `ControllerSeams`.\n"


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

    def test_scala_members_that_moved_under_a_breaking_line_about_something_else_are_refused(self):
        old = "\n".join((OLD_HEADER, OLD_SEAMS, OLD_REQUIRED)) + "\n"
        problems = self.judge(old, changelog(V060), MOVED, changelog(V300_UNRELATED, V060))
        self.assertEqual(1, len(problems))
        self.assertIn("does not name BaselineHeader, controllerSeams, required", problems[0])
        self.assertIn(OLD_REQUIRED, problems[0])

    def test_scala_members_that_moved_and_are_named_hold(self):
        old = "\n".join((OLD_HEADER, OLD_SEAMS, OLD_REQUIRED)) + "\n"
        self.assertEqual([], self.judge(old, changelog(V060), MOVED, changelog(V300_NAMED, V060)))

    def test_a_lost_member_is_named_as_a_word_not_as_a_piece_of_other_words(self):
        """`face` sits inside `surface`: the announcement does not name the lost member `face`."""
        old = "jvm ratchets.Thing.face(x: Int): Int\n"
        log = "### v0.7.0\n\n- BREAKING: the surface of the library changed.\n"
        problems = self.judge(old, changelog(V060), "", log + "\n" + changelog(V060))
        self.assertEqual(1, len(problems))
        self.assertIn("does not name face", problems[0])

    def test_a_parameter_added_to_one_of_several_same_named_functions_must_be_named_with_its_module(self):
        """`spec_for` exists in many modules: a BREAKING line saying only `spec_for` does not name `concept_gate.spec_for`."""
        old = "py concept_gate.spec_for(registry)\npy py_types.spec_for(registry)\n"
        new = "py concept_gate.spec_for(registry, covered)\npy py_types.spec_for(registry)\n"
        bare = "### v0.7.0\n\n- BREAKING: `spec_for` takes the languages covered.\n"
        qualified = "### v0.7.0\n\n- BREAKING: `concept_gate.spec_for` takes `covered`.\n"
        problems = self.judge(old, changelog(V060), new, changelog(bare, V060))
        self.assertEqual(1, len(problems))
        self.assertIn("does not name concept_gate.spec_for", problems[0])
        self.assertEqual([], self.judge(old, changelog(V060), new, changelog(qualified, V060)))

    def test_a_required_parameter_added_is_a_break_and_an_optional_one_is_not(self):
        old = "py gate_run.judge(spec: 'int', rows)\n"
        required = "py gate_run.judge(spec: 'int', rows, covered)\n"
        optional = "py gate_run.judge(spec: 'int', rows, covered=None, *, strict: 'bool' = False)\n"
        self.assertEqual(1, len(self.judge(old, changelog(V060), required, changelog(V061, V060))))
        self.assertEqual([], self.judge(old, changelog(V060), optional, changelog(V061, V060)))

    def test_a_changed_default_or_annotation_or_a_removed_parameter_is_a_break(self):
        old = "py gate_run.judge(spec: 'int', rows=1)\n"
        for changed in ("py gate_run.judge(spec: 'str', rows=1)", "py gate_run.judge(spec: 'int', rows=2)", "py gate_run.judge(spec: 'int')",
                        "py gate_run.judge(rows=1, spec: 'int')", "py gate_run.judge(spec: 'int', rows=1) -> 'int'"):
            with self.subTest(changed=changed):
                self.assertEqual(1, len(self.judge(old, changelog(V060), changed + "\n", changelog(V061, V060))))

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


SCALA = "jvm/src/main/scala/ratchets/Thing.scala"
SURFACE_BODY = "".join(f"jvm ratchets.Thing.member{n}: Int\n" for n in range(api_guard.JVM_SURFACE_FLOOR))


class SurfaceTest(unittest.TestCase):
    def tree(self, surface: str) -> Files:
        files = Files.in_memory()
        files.write_text(SCALA, "package ratchets\nobject Thing\n")
        if surface:
            files.write_text(api_guard.SURFACE, surface)
        return files

    def test_a_surface_written_from_these_sources_is_read_without_its_header(self):
        files = self.tree("")
        files.write_text(api_guard.SURFACE, api_guard.SOURCES_HEADER + api_guard.sources_fingerprint(files) + "\n" + SURFACE_BODY)
        self.assertEqual(api_guard.JVM_SURFACE_FLOOR, len(api_guard.surface_lines(files)))

    def test_a_missing_surface_could_not_be_measured(self):
        with self.assertRaisesRegex(api_guard.CouldNotMeasure, "run bin/measure-self"):
            api_guard.surface_lines(self.tree(""))

    def test_a_surface_from_other_sources_could_not_be_measured(self):
        files = self.tree(api_guard.SOURCES_HEADER + "0" * 64 + "\n" + SURFACE_BODY)
        with self.assertRaisesRegex(api_guard.CouldNotMeasure, "other sources"):
            api_guard.surface_lines(files)

    def test_a_surface_below_the_floor_could_not_be_measured(self):
        files = self.tree("")
        files.write_text(api_guard.SURFACE, api_guard.SOURCES_HEADER + api_guard.sources_fingerprint(files) + "\njvm ratchets.Thing object\n")
        with self.assertRaisesRegex(api_guard.CouldNotMeasure, "fewer than the floor"):
            api_guard.surface_lines(files)

    def test_the_name_a_changelog_must_mention(self):
        self.assertEqual("BaselineHeader", api_guard.broken_name(OLD_HEADER))
        self.assertEqual("ExemptionSlack", api_guard.broken_name("jvm ratchets.bytecode.ExemptionSlack.<init>(a: Int)"))
        self.assertEqual("QualityReport", api_guard.broken_name("jvm ratchets.quality.QualityReport.main --root"))
        self.assertEqual("judge", api_guard.broken_name(OLD_JUDGE))


class TreeTest(unittest.TestCase):
    def test_the_library_snapshot_names_judge_and_the_jvm_entry_points(self):
        text = api_guard.measured(LIBRARY)
        self.assertIn("py gate_run.judge(", text)
        self.assertRegex(text, r"(?m)^jvm ratchets\.quality\.QualityReport\.main .*--root")
        self.assertIn("jvm ratchets.bytecode.CouplingBaseline.BaselineHeader: ", text)

    def test_the_checked_in_snapshot_is_the_tree(self):
        self.assertEqual(LIBRARY.read_text(api_guard.SNAPSHOT), api_guard.measured(LIBRARY))

    def test_check_without_a_snapshot_could_not_measure(self):
        files = Files.in_memory()
        files.write_text(api_guard.CHANGELOG, changelog(V060))
        with self.assertRaises(api_guard.CouldNotMeasure):
            api_guard.run("check", None, files, tool_git.InMemoryGitRepo())


if __name__ == "__main__":
    unittest.main()
