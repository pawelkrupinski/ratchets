"""THE RESULTS ARTIFACT (results.py, measured_rows.py): per gate and kind the measured totals, rows past a limit, frozen rows and
exception rows, from a JVM build's exported rows and from the rows a gate records while it judges; could not measure as a value;
the schema read back as written; the version it records is the changelog's."""
from __future__ import annotations

import json
import os
import unittest
from typing import List

from scratch_git import ScratchRepositoryCase, ROOT
from ratchets import api_guard, config
from ratchets import results
from ratchets.seams.tool_files import Files
from ratchets.version import VERSION

FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "results", "jvm-quality-rows.tsv")
COMPLEXITY = "quality/complexity.tsv"
LENGTH = "quality/length.tsv"
EXCEPTIONS = "quality/exceptions.tsv"
WHY = "settlement: walks every leg of a multi-currency trade in one pass, split once the ledger API lands"


def jvm_checkout() -> Files:
    files = Files.in_memory()
    with open(FIXTURE, encoding="utf-8") as handle:
        files.write_text("target/quality/rows.tsv", handle.read())
    files.write_text(COMPLEXITY, "# COMPLEXITY BASELINE\nlimit\tcognitive\t10\ncognitive\tsrc/main/scala/example/Ledger.scala:post\t12\n")
    files.write_text(LENGTH, "# LENGTH BASELINE\nlimit\tmethod-lines\t30\nmethod-lines\tsrc/main/scala/example/Ledger.scala:post\t41\n")
    files.write_text(EXCEPTIONS, f"# EXCEPTIONS\ncognitive\tsrc/main/scala/example/Billing.scala:settle\t2026-12-01\t{WHY}\t14\n")
    return files


def complexity_gate() -> results.Gate:
    return results.Gate("complexity", COMPLEXITY, "target/quality/rows.tsv", EXCEPTIONS)


class FromJvmRows(unittest.TestCase):
    def test_a_gate_reads_only_its_baselines_kinds_from_a_shared_rows_file(self) -> None:
        gate = results.gate_result(complexity_gate(), jvm_checkout())
        self.assertEqual(["cognitive"], list(gate["kinds"]))
        self.assertEqual({"sources": 40}, gate["scanned"])

    def test_measured_totals_past_limit_frozen_and_exception_rows(self) -> None:
        cognitive = results.gate_result(complexity_gate(), jvm_checkout())["kinds"]["cognitive"]
        self.assertEqual(10, cognitive["limit"])
        self.assertEqual({"rows": 3, "total": 30}, cognitive["measured"])
        self.assertEqual([{"key": "src/main/scala/example/Billing.scala:settle", "value": 14},
                          {"key": "src/main/scala/example/Ledger.scala:post", "value": 12}], cognitive["past_limit"])
        self.assertEqual([{"key": "src/main/scala/example/Ledger.scala:post", "value": 12}], cognitive["frozen"])
        self.assertEqual([{"key": "src/main/scala/example/Billing.scala:settle", "added": "2026-12-01", "why": WHY, "limit": 14}],
                         cognitive["exceptions"])

    def test_the_coupling_exemption_shape_is_read_by_its_own_columns(self) -> None:
        # `kind pattern limit|exempt owner why [added]` (a consumer's coupling-exemptions.tsv), beside the exception model's `kind key added why limit`
        files = Files.in_memory()
        files.write_text("rows.tsv", "ce\texample.api\t28\n")
        files.write_text(COMPLEXITY, "# BASELINE\nlimit\tnew-package-ce\t8\n")
        files.write_text("exemptions.tsv", "# kind<TAB>pattern<TAB>limit|exempt<TAB>owner<TAB>why[<TAB>added]\n"
                                           "ce\texample.api\t28\tcore\tapi composition: names one endpoint object per area\t2026-12-21\n"
                                           "class\texample.Main\texempt\tcore\tthe composition root\n")
        kept = results.gate_result(results.Gate("coupling", COMPLEXITY, "rows.tsv", "exemptions.tsv"), files)["exceptions"]["rows"]
        self.assertEqual([{"key": "example.api", "added": "2026-12-21", "why": "api composition: names one endpoint object per area", "limit": 28}],
                         kept["ce"])
        self.assertEqual([{"key": "example.Main", "added": "", "why": "the composition root", "limit": None}], kept["class"])

    def test_a_kind_with_no_limit_is_frozen_and_every_measured_row_is_past_it(self) -> None:
        files = Files.in_memory()
        files.write_text("rows.tsv", "ce\texample.A\t3\nce\texample.B\t1\n")
        files.write_text(COMPLEXITY, "# BASELINE\nce\texample.A\t3\n")
        ce = results.gate_result(results.Gate("coupling", COMPLEXITY, "rows.tsv", None), files)["kinds"]["ce"]
        self.assertIsNone(ce["limit"])
        self.assertEqual([{"key": "example.A", "value": 3}, {"key": "example.B", "value": 1}], ce["past_limit"])

    def test_ce_is_held_to_the_coupling_measures_new_package_ce_limit(self) -> None:
        files = Files.in_memory()
        files.write_text("rows.tsv", "limit\tnew-package-ce\t8\nce\texample.A\t28\nce\texample.B\t8\nce\texample.C\t3\n")
        files.write_text(COMPLEXITY, "# BASELINE\nlimit\tnew-package-ce\t8\nce\texample.A\t28\nce\texample.B\t8\nce\texample.C\t3\n")
        ce = results.gate_result(results.Gate("coupling", COMPLEXITY, "rows.tsv", None), files)["kinds"]["ce"]
        self.assertEqual(8, ce["limit"])
        self.assertEqual([{"key": "example.A", "value": 28}], ce["past_limit"])
        self.assertEqual(3, len(ce["frozen"]))

    def test_a_shared_exception_table_adds_no_kind_to_a_gate_and_is_whole_in_its_rows(self) -> None:
        files = jvm_checkout()
        files.write_text(EXCEPTIONS, files.read_text(EXCEPTIONS) + f"family\texample.Billing\t2026-12-02\t{WHY}\t3\n")
        gate = results.gate_result(complexity_gate(), files)
        self.assertEqual(["cognitive"], list(gate["kinds"]))
        self.assertEqual(["cognitive", "family"], sorted(gate["exceptions"]["rows"]))

    def test_a_second_gate_over_the_same_file_counts_its_own_kind(self) -> None:
        gate = results.gate_result(results.Gate("length", LENGTH, "target/quality/rows.tsv", None), jvm_checkout())
        self.assertEqual({"rows": 2, "total": 50}, gate["kinds"]["method-lines"]["measured"])
        self.assertEqual(["method-lines"], list(gate["kinds"]))


class CouldNotMeasure(unittest.TestCase):
    def test_no_rows_is_a_reason_and_null_counts_never_zero(self) -> None:
        gate = results.gate_result(results.Gate("complexity", COMPLEXITY, None, EXCEPTIONS), jvm_checkout())
        self.assertEqual("could-not-measure", gate["measured"]["state"])
        self.assertIn("no measured rows", gate["measured"]["reason"])
        cognitive = gate["kinds"]["cognitive"]
        self.assertIsNone(cognitive["measured"])
        self.assertIsNone(cognitive["past_limit"])
        self.assertEqual(1, len(cognitive["frozen"]))

    def test_a_missing_rows_file_names_the_file(self) -> None:
        gate = results.gate_result(results.Gate("complexity", COMPLEXITY, "target/gone.tsv", None), jvm_checkout())
        self.assertEqual(("could-not-measure", "no file target/gone.tsv"), (gate["measured"]["state"], gate["measured"]["reason"]))

    def test_a_malformed_rows_file_is_could_not_measure(self) -> None:
        files = jvm_checkout()
        files.write_text("target/bad.tsv", "cognitive\tonly-two-cells\n")
        gate = results.gate_result(results.Gate("complexity", COMPLEXITY, "target/bad.tsv", None), files)
        self.assertEqual("could-not-measure", gate["measured"]["state"])
        self.assertIn("line 1", gate["measured"]["reason"])


class Schema(unittest.TestCase):
    def test_round_trip(self) -> None:
        document = results.results([complexity_gate()], jvm_checkout(), "a" * 40)
        self.assertEqual(document, results.load(results.dumps(document)))
        self.assertEqual(("ratchets-results", 3, VERSION), (document["schema"], document["version"], document["library"]))
        self.assertEqual([[]], [gate["languages"] for gate in document["gates"]], "a registry that declares nothing says nothing")

    def test_another_version_is_refused(self) -> None:
        document = results.results([], Files.in_memory(), None)
        document["version"] = 4
        with self.assertRaisesRegex(ValueError, "version 4"):
            results.load(json.dumps(document))

    def test_version_one_is_still_read_and_a_gate_carries_its_tables_languages(self) -> None:
        older = results.results([], Files.in_memory(), None)
        older["version"] = 1
        self.assertEqual(1, results.load(json.dumps(older))["version"])
        registry = config.parse(f"table-language\t{COMPLEXITY}\tScala,measurement\n")
        document = results.results([complexity_gate()], jvm_checkout(), "a" * 40, registry)
        self.assertEqual([["Scala", "measurement"]], [gate["languages"] for gate in document["gates"]])

    def test_the_gate_argument(self) -> None:
        self.assertEqual(results.Gate("q", "b.tsv", "r.tsv", None), results.parse_gate("name=q,baseline=b.tsv,rows=r.tsv"))
        with self.assertRaisesRegex(ValueError, "want name="):
            results.parse_gate("name=q,rows=r.tsv")

    def test_the_gate_argument_takes_several_exception_tables(self) -> None:
        gate = results.parse_gate("name=q,baseline=b.tsv,exceptions=a.tsv:b.tsv")
        self.assertEqual("a.tsv:b.tsv", gate.exceptions)

    def test_several_exception_tables_are_one_list_and_a_key_both_keep_counts_once(self) -> None:
        files = jvm_checkout()
        files.write_text("quality/more.tsv", f"cognitive\texample.Other\t2026-12-02\t{WHY}\nfamily\texample.Billing\t2026-12-02\t{WHY}\t3\n")
        kept_by_first = keys_of(results.exception_rows(files.read_text(EXCEPTIONS))["cognitive"])
        self.assertTrue(kept_by_first)
        files.write_text("quality/more.tsv", files.read_text("quality/more.tsv") + f"cognitive\t{kept_by_first[0]}\t2026-12-03\tsecond table\n")
        gate = results.gate_result(results.Gate("complexity", COMPLEXITY, "target/quality/rows.tsv", f"{EXCEPTIONS}:quality/more.tsv"), files)
        self.assertEqual("read", gate["exceptions"]["state"])
        self.assertEqual(["cognitive", "family"], sorted(gate["exceptions"]["rows"]))
        cognitive = gate["kinds"]["cognitive"]["exceptions"]
        self.assertEqual(sorted(kept_by_first + ["example.Other"]), keys_of(cognitive))
        self.assertNotIn("second table", [row["why"] for row in cognitive])

    def test_a_missing_second_table_is_could_not_measure_naming_it(self) -> None:
        gate = results.gate_result(results.Gate("complexity", COMPLEXITY, None, f"{EXCEPTIONS}:quality/none.tsv"), jvm_checkout())
        self.assertEqual("could-not-measure", gate["exceptions"]["state"])
        self.assertIn("quality/none.tsv", gate["exceptions"]["reason"])

    def test_the_version_is_the_changelogs_newest(self) -> None:
        with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as handle:
            newest = api_guard.newest_version(handle.read())
        self.assertEqual(".".join(map(str, newest or ())), VERSION)


SWIFT_BASELINE = "quality/swift-quality-baseline.tsv"
SWIFT_REGISTRY = f"quality-language\tswift\tbaseline={SWIFT_BASELINE};source-prefix=ios/;held-prefix=ios/App/\n"
FAMILY_ROOT = "pkg/ledger.py:Ledger"


def swift_files() -> Files:
    files = Files.in_memory()
    files.write_text(SWIFT_BASELINE, "# SWIFT\nlimit\tfile-lines\t300\n")
    files.write_text("rows.tsv", "file-lines\tios/App/Ledger.swift\t400\nfile-lines\tios/AppTests/LedgerTests.swift\t500\nfile-lines\tios/App/Small.swift\t10\n")
    return files


class HeldScope(unittest.TestCase):
    """A row measured outside the gate's held scope is reported, never gated: it is no remaining row (README: tests reported, not held)."""

    def kind(self, registry_text: str) -> results.Json:
        document = results.results([results.Gate("swift", SWIFT_BASELINE, "rows.tsv", None)], swift_files(), None, config.parse(registry_text))
        return document["gates"][0]["kinds"]["file-lines"]

    def test_a_row_outside_the_held_scope_is_reported_not_held_and_not_past_the_limit(self) -> None:
        file_lines = self.kind(SWIFT_REGISTRY)
        self.assertEqual([{"key": "ios/App/Ledger.swift", "value": 400}], file_lines["past_limit"])
        self.assertEqual([{"key": "ios/AppTests/LedgerTests.swift", "value": 500}], file_lines["reported_not_held"])

    def test_a_gate_with_no_held_option_holds_every_row_it_reads(self) -> None:
        file_lines = self.kind(f"quality-language\tswift\tbaseline={SWIFT_BASELINE};source-prefix=ios/\n")
        self.assertEqual(["ios/App/Ledger.swift", "ios/AppTests/LedgerTests.swift"], [row["key"] for row in file_lines["past_limit"]])
        self.assertEqual([], file_lines["reported_not_held"])

    def test_a_gate_no_registry_language_describes_holds_every_row(self) -> None:
        file_lines = self.kind("")
        self.assertEqual(2, len(file_lines["past_limit"]))
        self.assertEqual([], file_lines["reported_not_held"])

    def test_an_unmeasured_kind_reports_none_not_an_empty_list(self) -> None:
        files = swift_files()
        document = results.results([results.Gate("swift", SWIFT_BASELINE, None, None)], files, None, config.parse(SWIFT_REGISTRY))
        self.assertIsNone(document["gates"][0]["kinds"]["file-lines"]["reported_not_held"])


class NotMeasuredInThisRun(unittest.TestCase):
    """A kind the baseline freezes rows of that this run's measure emitted none of (a schedule-only measure) is not measured, never 0 remaining."""

    def kind(self, baseline_rows: str, measured_rows: str) -> results.Json:
        files = Files.in_memory()
        files.write_text("baseline.tsv", f"# BASELINE\nlimit\tmutation\t0\n{baseline_rows}")
        files.write_text("rows.tsv", f"scanned\tsources\t5\n{measured_rows}")
        return results.gate_result(results.Gate("mutation", "baseline.tsv", "rows.tsv", None), files)["kinds"]["mutation"]

    def test_frozen_rows_and_nothing_measured_is_not_measured_with_the_frozen_rows_kept(self) -> None:
        kind = self.kind("mutation\ta.py:f\t2\n", "")
        self.assertIsNone(kind["past_limit"])
        self.assertIsNone(kind["reported_not_held"])
        self.assertEqual([{"key": "a.py:f", "value": 2}], kind["frozen"])

    def test_frozen_rows_and_some_measured_is_unchanged(self) -> None:
        kind = self.kind("mutation\ta.py:f\t2\n", "mutation\ta.py:f\t2\n")
        self.assertEqual([{"key": "a.py:f", "value": 2}], kind["past_limit"])

    def test_nothing_frozen_and_nothing_measured_is_a_real_zero(self) -> None:
        kind = self.kind("", "")
        self.assertEqual([], kind["past_limit"])
        self.assertEqual({"rows": 0, "total": 0}, kind["measured"])


class FamilyComponents(unittest.TestCase):
    """A kept `family` row keeps the family's component rows (family_rows.left_to_table, the gate's own rule) while its score is within the row's limit."""

    def gate_kinds(self, table_limit: int) -> results.Json:
        files = Files.in_memory()
        files.write_text("families.tsv", "# BASELINE\nlimit\tfamily\t20\nlimit\tfamily-bypass\t0\n")
        files.write_text("rows.tsv", f"family\t{FAMILY_ROOT}\t30\nfamily-bypass\t{FAMILY_ROOT}\t4\nfamily-bypass\tpkg/other.py:Other\t2\n")
        files.write_text("exceptions.tsv", f"# EXCEPTIONS\nfamily\t{FAMILY_ROOT}\t2026-12-01\t{WHY}\t{table_limit}\n")
        return results.gate_result(results.Gate("families", "families.tsv", "rows.tsv", "exceptions.tsv"), files)["kinds"]

    def test_a_kept_family_keeps_its_component_rows(self) -> None:
        self.assertEqual([FAMILY_ROOT], self.gate_kinds(30)["family-bypass"]["kept_by_family"])

    def test_a_family_past_its_rows_limit_is_held_again(self) -> None:
        self.assertEqual([], self.gate_kinds(29)["family-bypass"]["kept_by_family"])


LONG = "#!/bin/bash\n" + ":\n" * 151
SHELL_BASELINE = "quality/shell-baseline.tsv"
DESIGN_REGISTRY = "\n".join([
    "setting\tpython-roots\tpkg", "setting\tdesign-rules\tdesign-rules.tsv", "setting\tdesign-exemptions\tdesign-exemptions.tsv",
    "setting\tdesign-baseline\tdesign-baseline.tsv", "table\tdesign-exemptions.tsv\ttrailers=Naming:suffix,abbreviation", ""])


class RecordedByTheGate(ScratchRepositoryCase):
    """A gate run with RATCHETS_RESULTS_DIR records the rows it judged; `results --from-dir` turns them into the artifact."""

    def recorded_by(self, gate: str) -> results.Json:
        """`gate`'s update run with RATCHETS_RESULTS_DIR set (it must exit 0), then `results --from-dir`: the document."""
        recorded = os.path.join(self.dir, "recorded")
        os.environ[results.measured_rows.ENVIRONMENT] = recorded
        self.addCleanup(os.environ.pop, results.measured_rows.ENVIRONMENT, None)
        update = self.run_python("-m", gate, "update")
        self.assertEqual(0, update.returncode, update.stdout + update.stderr)
        out = os.path.join(self.dir, "ratchets-results.json")
        done = self.run_python("-m", "ratchets.results", "--out", out, "--from-dir", recorded)
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        with open(out, encoding="utf-8") as handle:
            return results.load(handle.read())

    def test_the_shell_gate_records_and_results_reads(self) -> None:
        self.commit({"ratchets.tsv": "", "bin/long.sh": LONG}, "a long script")
        document = self.recorded_by("ratchets.shell_gate")
        self.assertTrue(os.path.isfile(os.path.join(self.dir, "recorded", SHELL_BASELINE)))
        [gate] = document["gates"]
        self.assertEqual(("shell gate", SHELL_BASELINE, "measured"), (gate["name"], gate["baseline"]["path"], gate["measured"]["state"]))
        self.assertEqual([{"key": "bin/long.sh", "value": 151}], gate["kinds"]["shell-lines"]["past_limit"])
        self.assertEqual(40, len(document["commit"]))

    def test_the_design_gate_records_the_keys_its_exemptions_table_keeps(self) -> None:
        kept = "suffix\tpkg/cache.py:CacheHandler\t2026-12-20\tfirst-read tree: the naming rules now read it, kept so it only falls\t1\n"
        self.commit({"ratchets.tsv": DESIGN_REGISTRY, "design-rules.tsv": "", "design-exemptions.tsv": kept,
                     "pkg/cache.py": "class CacheHandler:\n    pass\n", "pkg/store.py": "class StoreHandler:\n    pass\n"}, "two")
        [gate] = self.recorded_by("ratchets.design_check")["gates"]
        suffix = gate["kinds"]["suffix"]
        self.assertEqual(["pkg/cache.py:CacheHandler", "pkg/store.py:StoreHandler"], keys_of(suffix["past_limit"]))
        self.assertEqual(["pkg/store.py:StoreHandler"], keys_of(suffix["frozen"]))
        self.assertEqual(["pkg/cache.py:CacheHandler"], keys_of(suffix["exceptions"]))

    def test_nothing_recorded_or_named_is_exit_2(self) -> None:
        self.commit({"ratchets.tsv": ""}, "empty")
        done = self.run_python("-m", "ratchets.results", "--out", os.path.join(self.dir, "out.json"))
        self.assertEqual(2, done.returncode, done.stdout + done.stderr)


def keys_of(rows: List[results.Json]) -> List[str]:
    return sorted(str(row["key"]) for row in rows)


if __name__ == "__main__":
    unittest.main()
