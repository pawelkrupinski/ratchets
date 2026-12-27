"""The redundant-tests report (redundant_tests.py) and its opt-in gate (redundant_tests_gate.py) over mutation reports in the
mutation-testing-elements shape stryker4s 0.16.1 wrote (fixtures/reports/mutation-report.json: `testFiles`, `coveredBy`, `killedBy`). That
real report has ONE test, so the cases here are built in its shape with several: the must-match (a test whose kills another test also
makes), the must-not-match (a test with a unique kill), the pair, the zero-kill test and each way the report cannot tell (exit 2)."""
from __future__ import annotations

import json
import unittest
from typing import Any, Dict, List, Optional, Set, Tuple

from report_fixtures import fixture
from scratch_git import ScratchRepositoryCase
from ratchets import redundant_tests

SOURCE = "src/main/scala/demo/Calc.scala"
TESTS = {"demo/AlphaSpec.scala": ["a1"], "demo/BetaSpec.scala": ["b1"], "demo/GammaSpec.scala": ["c1", "c2"],
         "demo/DeltaSpec.scala": ["d1"], "demo/ZeroSpec.scala": ["z1"]}
#  a1 kills m1 m2, both also killed by b1 (b1 has m3 alone): a1 is redundant. c1 and c2 kill only m4 together: a pair.
#  d1 kills m5 alone: kept. z1 runs through m1 and kills nothing.
KILLS: Dict[str, List[str]] = {"m1": ["a1", "b1"], "m2": ["a1", "b1"], "m3": ["b1"], "m4": ["c1", "c2"], "m5": ["d1"]}


def report(kills: Optional[Dict[str, List[str]]] = None, tests: Optional[Dict[str, List[str]]] = None, drop: Tuple[str, ...] = ()) -> str:
    """A report of the real shape: `testFiles` (one test named after its id), a Killed mutant per `kills` entry, one Survived."""
    kills = KILLS if kills is None else kills
    mutants: List[Dict[str, Any]] = [
        {"id": mutant, "mutatorName": "ConditionalExpression", "replacement": "true", "status": "Killed",
         "location": {"start": {"line": number + 4, "column": 1}, "end": {"line": number + 4, "column": 9}},
         "coveredBy": sorted(set(by) | ({"z1"} if mutant == "m1" else set())), "killedBy": by}
        for number, (mutant, by) in enumerate(kills.items())]
    mutants.append({"id": "m9", "mutatorName": "EqualityOperator", "replacement": "!=", "status": "Survived", "coveredBy": ["a1"]})
    for mutant in mutants:
        for key in drop:
            mutant.pop(key, None)
    return json.dumps({"schemaVersion": "2", "projectRoot": "@ROOT@", "files": {SOURCE: {"mutants": mutants}},
                       "testFiles": {path: {"tests": [{"id": i, "name": f"test {i}"} for i in ids]} for path, ids in (tests or TESTS).items()}})


def real_report() -> str:
    return fixture("mutation-report.json", "/p")


def killers_named(text: str) -> Set[str]:
    return {i for body in json.loads(text)["files"].values() for m in body["mutants"] for i in m.get("killedBy", [])}


def names(verdicts: Any) -> List[str]:
    return sorted(v.test.id for v in verdicts)


class Analysis(unittest.TestCase):
    def test_a_test_whose_kills_another_test_also_makes_is_redundant_and_one_with_a_unique_kill_is_not(self) -> None:
        analysis = redundant_tests.analysis_of(report())
        self.assertEqual(["a1"], names(analysis.redundant))
        self.assertEqual(2, len(analysis.redundant[0].kills))
        kept = {v.test.id for v in analysis.redundant} | {v.test.id for group, _ in analysis.groups for v in group} | {v.test.id for v in analysis.zero_kills}
        self.assertFalse({"b1", "d1"} & kept)

    def test_two_tests_killing_the_same_unique_mutant_are_a_group_never_both_deletable(self) -> None:
        analysis = redundant_tests.analysis_of(report())
        self.assertEqual(1, len(analysis.groups))
        members, mutants = analysis.groups[0]
        self.assertEqual(["c1", "c2"], names(members))
        self.assertEqual(1, len(mutants))
        self.assertNotIn("c1", names(analysis.redundant))
        self.assertIn("one of demo/GammaSpec.scala: test c1, demo/GammaSpec.scala: test c2 is redundant", redundant_tests.render(analysis, "r.json"))

    def test_a_test_that_kills_nothing_is_listed_apart_with_the_mutants_it_covers(self) -> None:
        analysis = redundant_tests.analysis_of(report())
        self.assertEqual(["z1"], names(analysis.zero_kills))
        self.assertEqual(1, analysis.zero_kills[0].covers)
        self.assertEqual((), analysis.zero_kills[0].kills)

    def test_a_mutant_with_a_killer_outside_the_pair_frees_both_members(self) -> None:
        kills = {**KILLS, "m4": ["c1", "c2", "d1"]}
        analysis = redundant_tests.analysis_of(report(kills))
        self.assertEqual(0, len(analysis.groups))
        self.assertEqual(["a1", "c1", "c2"], names(analysis.redundant))

    def test_the_counts_the_gate_freezes_are_per_test_file(self) -> None:
        analysis = redundant_tests.analysis_of(report())
        counts = {file: analysis.count_in(file) for file in TESTS}
        self.assertEqual({"demo/AlphaSpec.scala": 1, "demo/BetaSpec.scala": 0, "demo/GammaSpec.scala": 2, "demo/DeltaSpec.scala": 0, "demo/ZeroSpec.scala": 1}, counts)

    def refused(self, text: str, why: str) -> None:
        with self.assertRaises(ValueError) as caught:
            redundant_tests.analysis_of(text)
        self.assertIn(why, str(caught.exception))

    def test_a_killed_mutant_without_killedby_is_could_not_measure_not_no_redundant_tests(self) -> None:
        self.refused(report(drop=("killedBy",)), "Killed with no `killedBy`")

    def test_a_runner_that_bails_at_the_first_failing_test_is_could_not_measure(self) -> None:
        self.refused(report({"m1": ["a1"], "m2": ["b1"], "m3": ["c1"]}), "ONE killing test")

    def test_a_report_without_testfiles_is_could_not_measure(self) -> None:
        document = json.loads(report())
        del document["testFiles"]
        self.refused(json.dumps(document), "no `testFiles`")

    def test_a_killer_the_testfiles_do_not_name_is_could_not_measure(self) -> None:
        self.refused(report({"m1": ["a1", "ghost"]}), "ghost")

    def test_a_report_with_no_killed_mutant_is_could_not_measure(self) -> None:
        self.refused(report({}), "no mutant is Killed")

    def test_the_real_stryker4s_report_names_its_test_and_killedby(self) -> None:
        self.assertEqual({"0"}, killers_named(real_report()))
        self.refused(real_report(), "ONE killing test")


class Gate(ScratchRepositoryCase):
    BASELINE = "quality/redundant-tests-baseline.tsv"
    REPORT = "target/mutation/report.json"

    def project(self, text: str, floor: int = 5) -> None:
        self.commit({"ratchets.tsv": f"setting\tredundant-tests-reports\t{self.REPORT}\nfloor\t{self.BASELINE}:test-files\t{floor}\n"
                                     "trailer\tRedundant\tadmits a row\n",
                     SOURCE: "package demo\n", **{path: "package demo\n" for path in TESTS}, self.REPORT: text.replace("@ROOT@", self.repo)}, "project")

    def gate(self, command: str) -> Tuple[int, str]:
        return self.run_module("redundant_tests_gate", command)

    def test_files_are_frozen_at_their_redundant_tests_and_a_file_with_none_has_no_row(self) -> None:
        self.project(report())
        code, out = self.gate("update")
        self.assertEqual(0, code, out)
        baseline = self.text(self.BASELINE)
        self.assertIn("redundant-tests\tdemo/GammaSpec.scala\t2\n", baseline)
        self.assertIn("redundant-tests\tdemo/AlphaSpec.scala\t1\n", baseline)
        self.assertNotIn("BetaSpec", baseline)
        self.assertNotIn("DeltaSpec", baseline)
        self.assertIn("limit\tredundant-tests\t0\n", baseline)
        self.commit({self.BASELINE: baseline}, "baseline")
        self.assertEqual(0, self.gate("check")[0])

    def test_a_new_redundant_test_is_refused(self) -> None:
        self.project(report())
        self.gate("update")
        self.commit({self.BASELINE: self.text(self.BASELINE)}, "baseline")
        grown = report(tests={**TESTS, "demo/DeltaSpec.scala": ["d1", "d2"]}, kills={**KILLS, "m5": ["d1", "d2"]})
        self.commit({self.REPORT: grown.replace("@ROOT@", self.repo)}, "a duplicate test")
        code, out = self.gate("check")
        self.assertEqual(1, code, out)
        self.assertIn("DeltaSpec", out)

    def test_the_report_command_lists_the_tests_with_their_kills(self) -> None:
        self.project(report())
        code, out = self.gate("report")
        self.assertEqual(0, code, out)
        self.assertIn("demo/AlphaSpec.scala: test a1  (kills 2, covers 3)", out)
        self.assertIn("kills src/main/scala/demo/Calc.scala:4 ConditionalExpression -> true", out)
        self.assertIn("one of demo/GammaSpec.scala: test c1, demo/GammaSpec.scala: test c2 is redundant", out)
        self.assertIn("ZERO KILLS (1)", out)
        self.assertNotIn("test b1", out)

    def test_a_report_that_cannot_tell_is_exit_2_for_every_command(self) -> None:
        self.project(report(drop=("killedBy",)))
        for command in ("check", "update", "report"):
            code, out = self.gate(command)
            self.assertEqual(2, code, out)
            self.assertIn("killedBy", out)

    def test_no_report_setting_and_no_report_found_are_not_a_pass(self) -> None:
        self.commit({"ratchets.tsv": "floor\tx:test-files\t1\n"}, "no setting")
        self.assertEqual(2, self.gate("check")[0])
        self.commit({"ratchets.tsv": f"setting\tredundant-tests-reports\t{self.REPORT}\n"}, "no report")
        code, out = self.gate("check")
        self.assertEqual(2, code, out)
        self.assertIn("did not run", out)

    def test_the_vacuity_floor_refuses_a_report_that_read_too_few_test_files(self) -> None:
        self.project(report(), floor=9)
        code, out = self.gate("check")
        self.assertEqual(2, code, out)
        self.assertIn("read 5 test-files, expected at least 9", out)


if __name__ == "__main__":
    unittest.main()
