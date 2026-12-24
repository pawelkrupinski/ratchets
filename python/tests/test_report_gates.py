"""THE REPORT GATES (uncovered_gate.py, mutants_gate.py over report_gate.py), run as tools over a scratch repository holding reports
the real tools wrote (fixtures/reports, their paths made this repository's): which rows are frozen, held, refused and admitted by
their trailer, and each way the measure is no verdict (exit 2, never 0)."""
from __future__ import annotations

import os
import re
import unittest
from typing import Dict, Optional, Tuple

from scratch_git import ScratchRepositoryCase

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "reports")
CALC = "src/main/scala/demo/Calc.scala"
SOURCES = {CALC: "package demo\n", "src/main/scala/demo/Full.scala": "package demo\n"}


def fixture(name: str, root: str) -> str:
    with open(os.path.join(FIXTURES, name), encoding="utf-8") as handle:
        return handle.read().replace("@ROOT@", root)


class ReportGate(ScratchRepositoryCase):
    module = ""
    baseline = ""
    reports = ""
    setting_name = ""
    scanned = ""

    def registry(self, floor: int = 1, extra: str = "") -> str:
        return (f"setting\t{self.setting_name}-reports\t{self.reports}\nfloor\t{self.baseline}:{self.scanned}\t{floor}\n"
                f"trailer\t{self.trailer}\tadmits a row\n{extra}")

    trailer = ""

    def project(self, report: str, extra: str = "", files: Optional[Dict[str, Optional[str]]] = None, floor: int = 1) -> str:
        return self.commit({"ratchets.tsv": self.registry(floor, extra), **SOURCES, **(files or {}), self.report_path: report}, "project")

    report_path = ""

    def gate(self, command: str, *argv: str) -> Tuple[int, str]:
        return self.run_module(self.module, command, *argv)

    def frozen(self, report: str) -> None:
        self.project(report)
        code, out = self.gate("update")
        self.assertEqual(0, code, out)
        self.commit({self.baseline: self.text(self.baseline)}, "baseline")

    def refused_as_unmeasured(self, report: str, why: str, extra: str = "", floor: int = 1) -> None:
        self.project(report, extra, floor=floor)
        for command in ("check", "update"):
            code, out = self.gate(command)
            self.assertEqual(2, code, out)
            self.assertIn(why, out)


class Uncovered(ReportGate):
    module, baseline, setting_name, scanned, trailer = "uncovered_gate", "quality/uncovered-baseline.tsv", "uncovered", "coverage-files", "Coverage"
    reports = "target/scala-*/scoverage-report/scoverage.xml"
    report_path = "target/scala-2.13/scoverage-report/scoverage.xml"

    def test_a_file_is_frozen_at_its_uncovered_statements_then_held(self) -> None:
        self.frozen(fixture("scoverage.xml", self.repo))
        self.assertIn("limit\tuncovered\t0\n", self.text(self.baseline))
        self.assertIn(f"uncovered\t{CALC}\t8\n", self.text(self.baseline))
        self.assertEqual(0, self.gate("check")[0])

    def test_coverage_rising_is_refused_until_update_records_it(self) -> None:
        self.frozen(fixture("scoverage.xml", self.repo))
        covered = fixture("scoverage.xml", self.repo).replace('invocation-count="0"', 'invocation-count="2"', 1)
        self.commit({self.report_path: covered}, "tested")
        code, out = self.gate("check")
        self.assertEqual(1, code, out)
        self.assertIn("UNRECORDED", out)
        self.assertEqual(0, self.gate("update")[0])
        self.assertIn(f"uncovered\t{CALC}\t7\n", self.text(self.baseline))

    def test_a_file_covered_in_full_has_no_row(self) -> None:
        self.frozen(fixture("scoverage.xml", self.repo))
        covered = fixture("scoverage.xml", self.repo).replace('invocation-count="0"', 'invocation-count="1"')
        self.commit({self.report_path: covered}, "all tested")
        self.assertEqual(0, self.gate("update")[0])
        self.assertNotIn(CALC, self.text(self.baseline))
        self.assertEqual(0, self.gate("check")[0])

    def with_new_file(self, message: str) -> Tuple[str, str]:
        """The baseline frozen, then ONE commit (`message`) adding a source whose report row is uncovered, its baseline row recorded:
        the commits before it and it."""
        self.frozen(fixture("scoverage.xml", self.repo))
        before = self.commit({"README": "x"}, "before")
        report = fixture("scoverage.xml", self.repo)
        start = re.search(r"<statement\s", report)
        assert start is not None
        statement = report[start.start():report.index("</statement>") + len("</statement>")]
        grown = report.replace("</statements>", statement.replace("Calc.scala", "New.scala") + "</statements>", 1).replace(
            'statement-count="11"', 'statement-count="12"', 1)
        self.write(self.report_path, grown)
        self.write("src/main/scala/demo/New.scala", "package demo\n")
        code, out = self.gate("update")
        self.assertEqual(1, code, out)  # a rise recorded: said, exit non-zero
        self.assertIn("New.scala", out)
        return before, self.commit({self.baseline: self.text(self.baseline), self.report_path: grown, "src/main/scala/demo/New.scala": "package demo\n"}, message)

    def test_a_new_file_with_uncovered_statements_is_refused_without_the_trailer(self) -> None:
        before, head = self.with_new_file("new file\n\nDesign: wrong trailer")
        code, out = self.gate("check", "--range", f"{before}..{head}")
        self.assertEqual(1, code, out)
        self.assertIn("GREW", out)
        self.assertIn("New.scala", out)

    def test_a_new_file_with_uncovered_statements_lands_with_the_coverage_trailer(self) -> None:
        before, head = self.with_new_file("new file\n\nCoverage: glue the wiring tests will reach")
        code, out = self.gate("check", "--range", f"{before}..{head}")
        self.assertEqual(0, code, out)

    def test_cobertura_and_lcov_keys_resolve_against_their_sources(self) -> None:
        self.reports = "cobertura.xml coverage.lcov"
        self.report_path = "cobertura.xml"
        self.project(fixture("coveragepy-cobertura.xml", self.repo), files={
            "pkg/calc.py": "x = 1\n", "pkg/__init__.py": "", "coverage.lcov": fixture("coveragepy.lcov", self.repo)})
        self.assertEqual(0, self.gate("update")[0])
        self.assertIn("uncovered\tpkg/calc.py\t5\n", self.text(self.baseline))
        self.assertNotIn("pkg/__init__.py", self.text(self.baseline))

    def test_no_report_setting_names_the_gap(self) -> None:
        self.commit({"ratchets.tsv": "", **SOURCES}, "none")
        code, out = self.gate("check")
        self.assertEqual(2, code, out)
        self.assertIn("no `setting uncovered-reports`", out)

    def test_no_report_found_is_not_a_pass(self) -> None:
        self.commit({"ratchets.tsv": self.registry(), **SOURCES}, "no report")
        code, out = self.gate("check")
        self.assertEqual(2, code, out)
        self.assertIn("did not run", out)

    def test_an_unreadable_report_is_not_a_pass(self) -> None:
        self.refused_as_unmeasured("<scoverage><oops", "unreadable XML")

    def test_a_report_cut_short_is_not_a_pass(self) -> None:
        self.refused_as_unmeasured(fixture("scoverage.xml", self.repo).replace('statement-count="11"', 'statement-count="40"', 1), "cut short")

    def test_a_report_naming_no_file_is_not_a_pass(self) -> None:
        self.refused_as_unmeasured('<scoverage statement-count="0"><packages/></scoverage>', "name no file")

    def test_the_vacuity_floor_refuses_a_report_that_read_too_few_files(self) -> None:
        self.refused_as_unmeasured(fixture("scoverage.xml", self.repo), "read 1 coverage-files, expected at least 5", floor=5)

    def test_the_skip_pattern_leaves_generated_sources_out_and_all_skipped_is_no_measure(self) -> None:
        self.project(fixture("scoverage.xml", self.repo), extra="setting\tuncovered-skip\tdemo/\n")
        code, out = self.gate("check")
        self.assertEqual(2, code, out)
        self.assertIn("outside the skip pattern", out)

    def test_the_newest_of_two_reports_naming_a_file_wins(self) -> None:
        self.reports = "target/*/report.xml"
        older = fixture("scoverage.xml", self.repo)
        newer = older.replace('invocation-count="0"', 'invocation-count="1"')
        self.project(older, files={"target/a/report.xml": older, "target/b/report.xml": newer})
        os.utime(os.path.join(self.repo, "target/a/report.xml"), (1, 1))
        self.assertEqual(0, self.gate("update")[0])
        self.assertNotIn(CALC, self.text(self.baseline))

    def test_a_results_directory_records_the_measured_rows(self) -> None:
        self.project(fixture("scoverage.xml", self.repo))
        results = os.path.join(self.dir, "results")
        os.environ["RATCHETS_RESULTS_DIR"] = results
        self.addCleanup(os.environ.pop, "RATCHETS_RESULTS_DIR", None)
        self.assertEqual(0, self.gate("update")[0])
        with open(os.path.join(results, self.baseline), encoding="utf-8") as handle:
            recorded = handle.read()
        self.assertIn(f"gate=uncovered\tbaseline={self.baseline}", recorded)
        self.assertIn(f"uncovered\t{CALC}\t8\n", recorded)
        self.assertIn("scanned\tcoverage-files\t1\n", recorded)


class SurvivingMutants(ReportGate):
    module, baseline, setting_name, scanned, trailer = "mutants_gate", "quality/mutants-baseline.tsv", "mutants", "mutated-files", "Mutation"
    reports = "target/stryker4s-report/*/report.json"
    report_path = "target/stryker4s-report/1798153941456/report.json"

    def test_a_file_is_frozen_at_its_survivors_then_held_and_a_clean_file_has_no_row(self) -> None:
        self.frozen(fixture("mutation-report.json", self.repo))
        self.assertIn(f"surviving-mutants\t{CALC}\t9\n", self.text(self.baseline))
        self.assertNotIn("Full.scala", self.text(self.baseline))
        self.assertIn("limit\tsurviving-mutants\t0\n", self.text(self.baseline))
        self.assertEqual(0, self.gate("check")[0])

    def test_a_new_survivor_in_a_clean_file_is_refused_with_no_row_to_hide_in(self) -> None:
        self.frozen(fixture("mutation-report.json", self.repo))
        grown = fixture("mutation-report.json", self.repo).replace('"mutants":[]', '"mutants":[{"id":"99","status":"Survived"}]')
        self.commit({self.report_path: grown}, "weaker tests")
        code, out = self.gate("check")
        self.assertEqual(1, code, out)
        self.assertIn("Full.scala", out)
        self.assertIn("past the limit 0", out)

    def test_a_kill_is_refused_until_update_records_it(self) -> None:
        self.frozen(fixture("mutation-report.json", self.repo))
        killed = fixture("mutation-report.json", self.repo).replace('"status":"Survived"', '"status":"Killed"', 1)
        self.commit({self.report_path: killed}, "sharper tests")
        code, out = self.gate("check")
        self.assertEqual(1, code, out)
        self.assertIn("UNRECORDED", out)
        self.assertEqual(0, self.gate("update")[0])
        self.assertIn(f"surviving-mutants\t{CALC}\t8\n", self.text(self.baseline))

    def with_new_survivor(self, message: str) -> Tuple[str, str]:
        """The baseline frozen, then ONE commit (`message`) with a survivor in the clean file and its baseline row: the commits before it and it."""
        self.frozen(fixture("mutation-report.json", self.repo))
        before = self.commit({"README": "x"}, "before")
        grown = fixture("mutation-report.json", self.repo).replace('"mutants":[]', '"mutants":[{"id":"99","status":"Survived"}]')
        self.write(self.report_path, grown)
        code, out = self.gate("update")
        self.assertEqual(1, code, out)
        return before, self.commit({self.baseline: self.text(self.baseline), self.report_path: grown}, message)

    def test_a_new_survivor_row_is_refused_without_the_mutation_trailer(self) -> None:
        before, head = self.with_new_survivor("weaker\n\nCoverage: wrong trailer")
        code, out = self.gate("check", "--range", f"{before}..{head}")
        self.assertEqual(1, code, out)
        self.assertIn("GREW", out)

    def test_a_new_survivor_row_lands_with_the_mutation_trailer(self) -> None:
        before, head = self.with_new_survivor("weaker\n\nMutation: generated glue, pinned by the contract tests")
        code, out = self.gate("check", "--range", f"{before}..{head}")
        self.assertEqual(0, code, out)

    def test_an_unfinished_report_is_not_a_pass(self) -> None:
        self.refused_as_unmeasured(fixture("mutation-report.json", self.repo).replace('"status":"Killed"', '"status":"Pending"', 1), "Pending")

    def test_a_report_with_no_files_object_is_not_a_pass(self) -> None:
        self.refused_as_unmeasured('{"schemaVersion":"2"}', "no `files` object")

    def test_no_report_found_is_not_a_pass(self) -> None:
        self.commit({"ratchets.tsv": self.registry(), **SOURCES}, "no report")
        code, out = self.gate("check")
        self.assertEqual(2, code, out)
        self.assertIn("did not run", out)

    def test_the_vacuity_floor_refuses_a_report_that_read_too_few_files(self) -> None:
        self.refused_as_unmeasured(fixture("mutation-report.json", self.repo), "read 2 mutated-files, expected at least 9", floor=9)


if __name__ == "__main__":
    unittest.main()
