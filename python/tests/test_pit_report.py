"""pit_report over PIT 1.31.1's mutations.xml (tests/fixtures/reports/pit-mutations.xml: mutants of a real run, one of each
kind, their classes and members renamed to neutral ones)."""
from __future__ import annotations

import json
import os
import unittest
from typing import Dict, List

from ratchets import mutants_gate
from ratchets import pit_report
from ratchets.seams.tool_files import Files

FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "reports", "pit-mutations.xml")
XML = Files.here().read_text(FIXTURE)
SOURCES = "app/src/main/java"


def converted() -> List[pit_report.Mutant]:
    return pit_report.mutants_of(XML, lambda path: path)


def statuses(description: str) -> Dict[str, int]:
    found = [m.status for m in converted() if m.description.startswith(description)]
    return {status: found.count(status) for status in set(found)}


def checkout() -> Files:
    files = Files.in_memory()
    for number in (1, 2, 3):
        files.write_text(f"{SOURCES}/sample/shop/Part{number}.kt", "")
    files.write_text("mutations.xml", XML)
    return files


# Part1: a NoCoverage return and a surviving call of the project's own; Part2: one survivor beside an ignored null check
SURVIVING = {f"/work/{SOURCES}/sample/shop/Part1.kt": 2, f"/work/{SOURCES}/sample/shop/Part2.kt": 1,
             f"/work/{SOURCES}/sample/shop/Part3.kt": 0}


class MutantTest(unittest.TestCase):
    def test_a_mutant_keeps_its_file_line_mutator_and_status(self) -> None:
        survived = [m for m in converted() if "boolean return" in m.description]
        self.assertEqual([("sample/shop/Part2.kt", 79, "BooleanTrueReturnValsMutator", "Survived")],
                         [(m.path, m.line, m.mutator, m.status) for m in survived])

    def test_a_timed_out_mutant_is_detected(self) -> None:
        self.assertIn("Timeout", [m.status for m in converted()])

    def test_a_surviving_compiler_null_check_is_ignored_and_the_projects_own_removed_call_is_not(self) -> None:
        self.assertEqual({"Ignored": 1}, statuses("removed call to kotlin/jvm/internal/Intrinsics::"))
        self.assertEqual({"Survived": 1}, statuses("removed call to sample/shop/Ledger::"))

    def test_a_resumed_coroutines_rethrow_is_ignored_unless_a_test_killed_it(self) -> None:
        self.assertEqual({"Ignored": 1, "Killed": 1}, statuses("removed call to kotlin/ResultKt::throwOnFailure"))

    def test_a_copy_of_an_inline_function_is_left_out_and_its_neighbours_are_not(self) -> None:
        self.assertIn("$$inlined$", XML)
        self.assertEqual(XML.count("<mutation ") - 1, len(converted()))
        self.assertNotIn("sample/shop/Part4.kt", {m.path for m in converted()})

    def test_a_status_pit_does_not_have_and_an_empty_report_are_refused(self) -> None:
        with self.assertRaisesRegex(ValueError, "unknown PIT status"):
            pit_report.mutants_of(XML.replace("status='SURVIVED'", "status='LOST'"), lambda path: path)
        with self.assertRaisesRegex(ValueError, "no mutation"):
            pit_report.mutants_of("<mutations/>", lambda path: path)


class CommandTest(unittest.TestCase):
    def test_the_report_written_is_what_the_mutants_gate_counts(self) -> None:
        files = checkout()
        self.assertEqual(0, pit_report.run(files, [".", "out/report.json", f"mutations.xml={SOURCES}"]))
        counted = mutants_gate.read(files.read_text("out/report.json"))
        self.assertEqual(SURVIVING, {entry.candidates[0]: entry.count for entry in counted})
        self.assertEqual("/work", json.loads(files.read_text("out/report.json"))["projectRoot"])

    def test_what_cannot_be_converted_is_exit_2_and_writes_nothing(self) -> None:
        for arguments in ([".", "report.json", "mutations.xml=elsewhere"], [".", "report.json", "mutations.xml"],
                          [".", "report.json", f"absent.xml={SOURCES}"], ["."]):
            files = checkout()
            self.assertEqual(2, pit_report.run(files, arguments), arguments)
            self.assertFalse(files.exists("report.json"))


if __name__ == "__main__":
    unittest.main()
