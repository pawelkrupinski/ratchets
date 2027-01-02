"""pit_report over a class's bytes: tests/fixtures/pit_classes holds a small Kotlin source, its compiled classes and the
report PIT 1.31.1 wrote over them, so every `<index>` is PIT's own."""
from __future__ import annotations

import os
import unittest
import xml.etree.ElementTree as ET
from typing import Dict, List, Set, Tuple

from ratchets import class_file
from ratchets import mutants_gate
from ratchets import pit_report
from ratchets.pit_compiled import CompiledClasses
from ratchets.seams.tool_files import Files

FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "pit_classes")
DISK = Files.here()
XML = DISK.read_text(os.path.join(FIXTURE, "mutations.xml"))
CLASSES = {name: DISK.read_bytes(path) for path in DISK.under(os.path.join(FIXTURE, "classes"))
           for name in [os.path.relpath(path, os.path.join(FIXTURE, "classes"))] if name.endswith(".class")}
SOURCES = "app/src/main/java"
Where = Tuple[str, int]  # a mutant's method and PIT's index
REPORT = [".", "report.json", f"mutations.xml={SOURCES}=classes"]


def judging(*log_calls: str) -> pit_report.Judging:
    return pit_report.Judging(tuple(f"removed call to {call}" for call in log_calls), CompiledClasses(CLASSES.__getitem__))


def ignored(mutator: str, judged: pit_report.Judging, xml: str = XML) -> Set[Where]:
    elements = [e for e in ET.fromstring(xml).iter("mutation") if mutator in e.findtext("mutator", "")]
    return {(e.findtext("mutatedMethod", ""), int(e.findtext("indexes/index", "0"))) for e in elements
            if pit_report.status_of(e, e.findtext("description", ""), judged) == "Ignored"}


def checkout(xml: str = XML, classes: Dict[str, bytes] = CLASSES) -> Files:
    files = Files.in_memory()
    files.write_text(f"{SOURCES}/sample/till/Till.kt", "")
    files.write_text("mutations.xml", xml)
    for name, data in classes.items():
        files.write_bytes(f"classes/{name}", data)
    return files


class UnitReturnTest(unittest.TestCase):
    def test_a_return_of_the_unit_constant_is_ignored(self) -> None:
        # the marker's return, a local's, a result's and a path that returns no Unit (close 60, owner, either) stay counted
        self.assertEqual({("close", 76), ("around", 83)}, ignored("NullReturnVals", judging()))

    def test_a_killed_one_stays_killed(self) -> None:
        self.assertEqual(set(), ignored("NullReturnVals", judging(), XML.replace("status='NO_COVERAGE'", "status='KILLED'")))


class SuspensionCheckTest(unittest.TestCase):
    def test_the_compilers_comparison_with_the_marker_is_ignored(self) -> None:
        # `either`, `same` and the hand-written `waiting` compare too, and stay counted; `owner`'s first call has default arguments
        self.assertEqual({("close", 56), ("around", 59), ("owner", 59), ("owner", 87)}, ignored("NegateConditionals", judging()))


class LogCallTest(unittest.TestCase):
    def test_only_the_named_call_is_ignored_and_none_by_default(self) -> None:
        # throwOnFailure is the compiler's (ignored either way); the project's own `ring` is counted
        compilers = ignored("VoidMethodCall", judging())
        self.assertNotIn(("complain", 5), compilers)
        named = ignored("VoidMethodCall", judging("sample/till/Warnings::warn"))
        self.assertEqual({("complain", 5)}, named - compilers)


class NumberingTest(unittest.TestCase):
    def test_every_removed_call_is_the_instruction_pit_numbered(self) -> None:
        compiled = CompiledClasses(CLASSES.__getitem__)
        found: List[Tuple[str, str]] = []
        for element in ET.fromstring(XML).iter("mutation"):
            if "VoidMethodCall" in element.findtext("mutator", ""):
                key = (element.findtext("mutatedMethod", ""), element.findtext("methodDescription", ""))
                method = compiled.methods(element.findtext("mutatedClass", ""))[key]
                index = int(element.findtext("indexes/index", "0"))
                member = next(i.member for i in method.instructions if i.index == index)
                assert member is not None
                found.append((element.findtext("description", ""), f"removed call to {member.owner}::{member.name}"))
        self.assertGreater(len(found), 10)
        self.assertEqual([described for described, _ in found], [numbered for _, numbered in found])

    def test_bytes_that_are_no_class_are_refused(self) -> None:
        for data in (b"text", CLASSES["sample/till/Till.class"][:100]):
            with self.assertRaisesRegex(ValueError, "class file"):
                class_file.methods_of(data)


class CommandTest(unittest.TestCase):
    def counted(self, *arguments: str) -> int:
        files = checkout()
        self.assertEqual(0, pit_report.run(files, [*arguments, *REPORT]))
        return sum(entry.count for entry in mutants_gate.read(files.read_text("report.json")))

    def test_the_classes_root_and_the_log_calls_lower_what_is_counted(self) -> None:
        files = checkout()
        self.assertEqual(0, pit_report.run(files, [".", "report.json", f"mutations.xml={SOURCES}"]))
        without = sum(entry.count for entry in mutants_gate.read(files.read_text("report.json")))
        self.assertEqual(without - 6, self.counted())
        self.assertEqual(without - 7, self.counted("--log-call=sample/till/Warnings::warn"))

    def test_classes_that_are_not_the_reports_are_exit_2_and_write_nothing(self) -> None:
        stale = {"a method gone": checkout(XML.replace("<mutatedMethod>close<", "<mutatedMethod>shut<")),
                 "an index past the end": checkout(XML.replace("<index>76</index>", "<index>9999</index>")),
                 "another instruction there": checkout(XML.replace("<index>76</index>", "<index>75</index>")),
                 "another line there": checkout(XML.replace("<lineNumber>22<", "<lineNumber>23<")),
                 "no class": checkout(classes={})}
        for case, files in stale.items():
            self.assertEqual(2, pit_report.run(files, REPORT), case)
            self.assertFalse(files.exists("report.json"), case)


if __name__ == "__main__":
    unittest.main()
