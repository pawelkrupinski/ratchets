"""The report readers (coverage_report.py, mutation_report.py) over reports the real tools wrote: sbt-scoverage 2.2.0 (scoverage.xml and
its Cobertura XML), coverage.py 7.18 (Cobertura XML, lcov) and stryker4s 0.16.1 (report.json) over tiny projects, their paths made
`@ROOT@`; and over the malformed reports that are no measure."""
from __future__ import annotations

import os
import unittest

from ratchets import coverage_report, mutation_report

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "reports")


def fixture(name: str) -> str:
    with open(os.path.join(FIXTURES, name), encoding="utf-8") as handle:
        return handle.read().replace("@ROOT@", "/work/repo")


class CoverageReports(unittest.TestCase):
    def test_scoverage_xml_counts_the_uncovered_statements_of_each_source(self) -> None:
        entries = coverage_report.entries_of(fixture("scoverage.xml"))
        self.assertEqual([(("/work/repo/src/main/scala/demo/Calc.scala",), 8)], [(e.candidates, e.uncovered) for e in entries])

    def test_scoverage_cobertura_counts_lines_of_hits_zero_and_leaves_the_junk_source_out(self) -> None:
        entries = coverage_report.entries_of(fixture("scoverage-cobertura.xml"))
        self.assertEqual(1, len(entries))
        self.assertEqual(("/work/repo/src/main/scala/demo/Calc.scala", "demo/Calc.scala"), entries[0].candidates)  # `--source` is no path
        self.assertEqual(8, entries[0].uncovered)

    def test_coveragepy_cobertura_and_lcov_agree(self) -> None:
        cobertura = coverage_report.entries_of(fixture("coveragepy-cobertura.xml"))
        lcov = coverage_report.entries_of(fixture("coveragepy.lcov"))
        self.assertEqual([("pkg/__init__.py", 0), ("pkg/calc.py", 5)], [(e.candidates[-1], e.uncovered) for e in cobertura])
        self.assertEqual([(("pkg/__init__.py",), 0), (("pkg/calc.py",), 5)], [(e.candidates, e.uncovered) for e in lcov])

    def test_an_ignored_statement_is_not_uncovered(self) -> None:
        text = fixture("scoverage.xml").replace('invocation-count="0" ignored="false"', 'invocation-count="0" ignored="true"')
        self.assertEqual(0, coverage_report.entries_of(text)[0].uncovered)

    def test_a_scoverage_report_cut_short_is_refused(self) -> None:
        with self.assertRaisesRegex(ValueError, "declares statement-count 11 but holds 10"):
            coverage_report.entries_of(fixture("scoverage.xml").replace("<statement ", "<other ", 1).replace("</statement>", "</other>", 1))

    def test_what_is_no_report_is_refused_naming_why(self) -> None:
        for text, why in (("", "not an scoverage.xml"), ("<html></html>", "root is <html>"), ("<scoverage><oops", "unreadable XML"),
                          ("SF:a.py\nDA:1,0\n", "no end_of_record"), ("SF:a.py\nDA:x\nend_of_record\n", "no DA")):
            with self.subTest(text=text), self.assertRaisesRegex(ValueError, why):
                coverage_report.entries_of(text)


class MutationReports(unittest.TestCase):
    def test_stryker4s_report_counts_survivors_and_lists_a_file_with_none(self) -> None:
        entries = mutation_report.entries_of(fixture("mutation-report.json"))
        self.assertEqual([("src/main/scala/demo/Calc.scala", 9), ("src/main/scala/demo/Full.scala", 0)],
                         [(e.candidates[-1], e.surviving) for e in entries])
        self.assertEqual("/work/repo/src/main/scala/demo/Calc.scala", entries[0].candidates[0])  # projectRoot first

    def test_no_coverage_counts_and_timeout_does_not(self) -> None:
        text = ('{"files": {"a.scala": {"mutants": [{"status": "NoCoverage"}, {"status": "Timeout"}, {"status": "Killed"}, '
                '{"status": "Survived"}, {"status": "CompileError"}]}}}')
        self.assertEqual(2, mutation_report.entries_of(text)[0].surviving)

    def test_what_is_no_finished_report_is_refused_naming_why(self) -> None:
        for text, why in (("", "unreadable JSON"), ("[]", "no `files` object"), ('{"files": []}', "no `files` object"),
                          ('{"files": {"a": 3}}', "not a file object"), ('{"files": {"a": {"mutants": 1}}}', "not a list"),
                          ('{"files": {"a": {"mutants": [{"status": "Pending"}]}}}', "status Pending")):
            with self.subTest(text=text), self.assertRaisesRegex(ValueError, why):
                mutation_report.entries_of(text)


if __name__ == "__main__":
    unittest.main()
