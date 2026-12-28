"""The Scala warnings gate (scala_warnings.py): each warning's kind by its message (WartRemover's prefix, scalac's lint texts, the
initialization checker's), the warnings file's format and its refusals, the rows per kind and file, and the gate's verdicts over
a scratch repository holding the warnings file a real lint compile wrote (fixtures/scala-warnings: its sbt project and capture):
the baseline holds, a rise or a moved warning is refused whatever a commit says unless the registry's trailer admits it, a fall
is to be recorded, and every measure that is no verdict (no file, another format, one source read twice, nothing read, a floor)
is exit 2."""
from __future__ import annotations

import contextlib
import dataclasses
import io
import os
import unittest
from typing import Optional, Tuple

from ratchets import config, scala_warnings, tables
import sbt_lint
from scratch_git import ScratchRepositoryCase, entered_checkout

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "scala-warnings")
CAPTURED = "target/ratchets/root.lint.warnings.tsv"
BASELINE = "quality/baselines/scala-warnings.tsv"
DEMO = "src/main/scala/demo/Demo.scala"


def captured() -> str:
    with open(os.path.join(FIXTURES, "root.lint.warnings.tsv"), encoding="utf-8") as handle:
        return handle.read()


CAPTURE = captured()


def planted(text: str, rows: Tuple[str, ...], drop: str) -> str:
    """`text` with `rows` added and the warning row holding `drop` taken out."""
    kept = [line for line in text.splitlines() if not (drop and line.startswith("warning\t") and drop in line)]
    return "".join(line + "\n" for line in kept + list(rows))


def warnings_file(*rows: str, sources: Tuple[str, ...] = ("a.scala",)) -> str:
    return "".join(line + "\n" for line in (scala_warnings.FORMAT, "module\tm", *(f"source\t{s}" for s in sources), *rows))


class Kinds(unittest.TestCase):
    def test_a_wart_is_its_name_in_kebab_case_and_an_unknown_wart_is_wart_other(self) -> None:
        self.assertEqual("wart-option-partial", scala_warnings.kind_of("[wartremover:OptionPartial] Option#get is disabled"))
        self.assertEqual("wart-as-instance-of", scala_warnings.kind_of("[wartremover:AsInstanceOf] asInstanceOf is disabled"))
        self.assertEqual("wart-java-net-url-constructors", scala_warnings.kind_of("[wartremover:JavaNetURLConstructors] x"))
        self.assertEqual("wart-other", scala_warnings.kind_of("[wartremover:OurOwnWart] x"))

    def test_each_wunused_choice_is_its_own_kind(self) -> None:
        for message, kind in (("unused import", "unused-imports"), ("unused private member", "unused-privates"),
                              ("private variable was mutated but not read", "unused-privates"),
                              ("unused local definition", "unused-locals"), ("unset local variable, consider using an immutable val instead", "unused-locals"),
                              ("unused explicit parameter in extension method f", "unused-explicits"),
                              ("unused implicit parameter", "unused-implicits"), ("unused pattern variable", "unused-patvars")):
            self.assertEqual(kind, scala_warnings.kind_of(message), message)

    def test_value_discard_nonunit_statement_and_safe_init_have_their_kinds_and_anything_else_is_scalac_other(self) -> None:
        self.assertEqual("value-discard", scala_warnings.kind_of("discarded non-Unit value of type Int. Add `: Unit` to discard silently."))
        self.assertEqual("nonunit-statement", scala_warnings.kind_of("unused value of type List[Int]"))
        for message in ("Access non-initialized value b. Calling trace:", "Call method f on an uninitialized (Cold) object. Calling trace:",
                        "Problematic object instantiation: arg 1 is not transitively initialized (Hot)."):
            self.assertEqual("safe-init", scala_warnings.kind_of(message), message)
        for message in ("method x in object Y is deprecated since 1.0", "A pure expression does nothing in statement position",
                        "unusedness is a word", "Catching is not a warning", "A type argument was inferred"):
            self.assertEqual("scalac-other", scala_warnings.kind_of(message), message)

    def test_every_kind_has_its_limit_row_and_none_is_named_twice(self) -> None:
        self.assertEqual(len(scala_warnings.KINDS), len(set(scala_warnings.KINDS)))
        limits = [row for row in scala_warnings.rows_of([]) if row[0] == "limit"]
        self.assertEqual([("limit", kind, 0.0) for kind in scala_warnings.KINDS], limits)


    def test_the_union_and_catch_warnings_have_their_kinds_by_the_3_10_1_texts(self) -> None:
        for message, kind in (("A type argument was inferred to be union type Int | String", "infer-union"),  # E225, captured from 3.10.1
                              ("Catching Throwable can lead to unexpected behavior", "unreasonable-catch"),  # E235, captured from 3.10.1
                              ("Catching everything can lead to unexpected behavior", "unreasonable-catch")):
            self.assertEqual(kind, scala_warnings.kind_of(message), message)
        for message in ("This may indicate a programming error.", "Catching Throwable is fine", "Type argument inferred to be union type"):
            self.assertEqual("scalac-other", scala_warnings.kind_of(message), message)


class Format(unittest.TestCase):
    def test_the_real_capture_reads_every_kind_the_fixture_planted_one_each(self) -> None:
        export = scala_warnings.parsed(CAPTURED, CAPTURE)
        self.assertEqual(("src/main/scala/demo/Clean.scala", DEMO), export.sources)
        kinds = sorted(w.kind for w in export.warnings)
        planted = ["nonunit-statement", "safe-init", "unused-imports", "unused-locals", "unused-privates", "value-discard",
                   *(f"wart-{name}" for name in ("as-instance-of", "default-arguments", "equals", "is-instance-of", "iterable-ops",
                                                 "null", "option-partial", "platform-default", "return", "string-plus-any", "throw",
                                                 "to-string", "try-partial", "var"))]
        self.assertEqual(sorted(planted), kinds)
        self.assertNotIn("\x1b", "".join(w.message for w in export.warnings))  # the checker's colours were stripped

    def test_another_format_an_empty_file_and_a_malformed_row_are_refused(self) -> None:
        with self.assertRaisesRegex(ValueError, "not a warnings file"):
            scala_warnings.parsed("x.tsv", "ratchets-export\t1\n")
        with self.assertRaisesRegex(ValueError, "x.tsv is empty"):
            scala_warnings.parsed("x.tsv", "")
        for row in ("warning\ta.scala\tseven\tunused import", "warning\ta.scala\t7", "sources\t2", "source\t"):
            with self.assertRaisesRegex(ValueError, "x.tsv:4: a malformed row"):
                scala_warnings.parsed("x.tsv", warnings_file(row))

    def test_rows_count_each_kind_per_file_and_a_file_without_warnings_has_none(self) -> None:
        export = scala_warnings.parsed("x.tsv", warnings_file("warning\ta.scala\t3\tunused import", "warning\ta.scala\t9\tunused import",
                                                              "warning\ta.scala\t4\t[wartremover:Var] var is disabled",
                                                              sources=("a.scala", "b.scala")))
        rows = [row for row in scala_warnings.rows_of([export]) if row[0] != "limit"]
        self.assertEqual([("unused-imports", "a.scala", 2.0), ("wart-var", "a.scala", 1.0)], rows)
        self.assertEqual({scala_warnings.SOURCES: 2}, scala_warnings.scanned_of([export]))

    def test_two_files_that_read_one_source_overlap(self) -> None:
        compile_export = scala_warnings.parsed("root.warnings.tsv", warnings_file())
        lint_export = scala_warnings.parsed("root.lint.warnings.tsv", warnings_file())
        self.assertEqual(["a.scala (root.warnings.tsv and root.lint.warnings.tsv)"], scala_warnings.overlapping([compile_export, lint_export]))
        self.assertEqual([], scala_warnings.overlapping([compile_export]))


REGISTRY = "".join(line + "\n" for line in (f"setting\tscala-warnings-baseline\t{BASELINE}", f"floor\t{BASELINE}:scala-sources\t2"))


class WarningsGate(ScratchRepositoryCase):
    """The gate over the real capture: the baseline `update` wrote from it, then a rise, a move, a fall and the refusals."""
    registry_extra = ""

    def setUp(self) -> None:
        super().setUp()
        self.commit({"ratchets.tsv": REGISTRY + self.registry_extra, "README": "x"}, "registry")
        self.write(CAPTURED, CAPTURE)
        self.assertEqual(0, self.run_gate("update")[0])
        self.base = self.commit({BASELINE: self.text(BASELINE)}, "baseline")

    def run_gate(self, command: str, rng: Optional[str] = None) -> Tuple[int, str]:
        _, git, checkout = entered_checkout(self.repo)
        said = io.StringIO()
        args = scala_warnings.gate_run.arguments(None, [command] + (["--range", rng] if rng else []), tuple(scala_warnings.COMMANDS), False)
        with contextlib.redirect_stderr(said), contextlib.redirect_stdout(said):
            try:
                code = scala_warnings.COMMANDS[command](git, checkout, args)
            except ValueError as e:  # what run_in turns into exit 2
                print(e)
                code = 2
        return code, said.getvalue()

    def plant(self, *rows: str, drop: str = "") -> None:
        """The capture with `rows` added and the warning row holding `drop` taken out."""
        self.write(CAPTURED, planted(CAPTURE, rows, drop))


class Verdicts(WarningsGate):
    def test_the_baseline_holds_every_planted_warning_and_names_what_it_read(self) -> None:
        baseline = self.text(BASELINE)
        self.assertIn(f"wart-option-partial\t{DEMO}\t1\n", baseline)
        self.assertIn(f"safe-init\t{DEMO}\t1\n", baseline)
        self.assertNotIn("Clean.scala", baseline)
        code, out = self.run_gate("check")
        self.assertEqual(0, code, out)
        self.assertIn("within", out)

    def test_a_baseline_without_a_kinds_limit_row_is_could_not_measure_until_update_writes_it(self) -> None:
        kept = "".join(line for line in self.text(BASELINE).splitlines(keepends=True) if not line.startswith(("limit\tsafe-init\t", "safe-init\t")))
        self.assertNotEqual(self.text(BASELINE), kept)
        self.write(BASELINE, kept)
        code, out = self.run_gate("check")
        self.assertEqual(2, code, out)
        self.assertIn("no `limit<TAB>safe-init<TAB>N` row", out)
        self.assertEqual(0, self.run_gate("update")[0])
        self.assertIn("limit\tsafe-init\t0\n", self.text(BASELINE))
        self.assertIn(f"safe-init\t{DEMO}\t1\n", self.text(BASELINE))
        self.assertEqual(0, self.run_gate("check")[0])

    def test_update_writes_the_same_bytes_twice(self) -> None:
        first = self.text(BASELINE)
        self.assertEqual(0, self.run_gate("update")[0])
        self.assertEqual(first, self.text(BASELINE))

    def test_a_new_warning_in_a_clean_file_is_refused(self) -> None:
        self.plant("warning\tsrc/main/scala/demo/Clean.scala\t5\t[wartremover:Null] null is disabled")
        code, out = self.run_gate("check")
        self.assertEqual(1, code, out)
        self.assertIn("wart-null src/main/scala/demo/Clean.scala: 1, past the limit 0 (no baseline row)", out)

    def test_a_warning_moved_to_another_file_is_refused_and_its_fall_is_to_be_recorded(self) -> None:
        self.plant("warning\tsrc/main/scala/demo/Clean.scala\t5\t[wartremover:Null] null is disabled", drop="[wartremover:Null]")
        code, out = self.run_gate("check")
        self.assertEqual(1, code, out)
        self.assertIn("GREW", out)
        self.assertIn(f"wart-null {DEMO} 1 -> within the limit", out)

    def test_a_fall_is_recorded_by_update_and_then_holds(self) -> None:
        self.plant(drop="unused import")
        self.assertEqual(1, self.run_gate("check")[0])
        self.assertEqual(0, self.run_gate("update")[0])
        self.assertFalse([line for line in self.text(BASELINE).splitlines() if line.startswith("unused-imports\t")])
        self.assertEqual(0, self.run_gate("check")[0])

    def test_update_never_records_a_rise_without_a_trailer_setting(self) -> None:
        before = self.text(BASELINE)
        self.plant("warning\tsrc/main/scala/demo/Clean.scala\t5\tunused import")
        code, out = self.run_gate("update")
        self.assertEqual(1, code, out)
        self.assertEqual(before, self.text(BASELINE))

    def test_a_baseline_grown_in_a_range_is_refused_whatever_the_commit_says(self) -> None:
        grown = self.text(BASELINE) + "unused-imports\tsrc/main/scala/demo/Clean.scala\t1\n"
        head = self.commit({BASELINE: grown}, "turn on more\n\nScala-warnings: freeze the new rows")
        self.plant("warning\tsrc/main/scala/demo/Clean.scala\t5\tunused import")
        code, out = self.run_gate("check", f"{self.base}..{head}")
        self.assertEqual(1, code, out)
        self.assertIn("GREW", out)


EXCEPTIONS = "quality/scala-warnings-exceptions.tsv"
WHY = "Demo.get: reads the one option the loader guarantees is set, and the alternative would hide that guarantee behind a default"
KEPT = f"wart-option-partial\t{DEMO}\t2026-12-25\t{WHY}\t1\n"


class Exceptions(WarningsGate):
    registry_extra = (f"setting\tscala-warnings-exceptions\t{EXCEPTIONS}\n"
                      f"table\t{EXCEPTIONS}\ttrailers=Warnings:wart-option-partial,wart-null,unused-imports;limited=yes\n")

    def keep(self, row: str = KEPT) -> None:
        self.write(EXCEPTIONS, row)
        self.assertEqual(0, self.run_gate("update")[0])

    def test_a_dated_row_keeps_the_warning_out_of_the_baseline_and_holds_it_to_its_limit(self) -> None:
        self.keep()
        self.assertNotIn(f"wart-option-partial\t{DEMO}", self.text(BASELINE))
        self.assertIn(f"safe-init\t{DEMO}\t1\n", self.text(BASELINE))  # the other kinds stay frozen
        code, out = self.run_gate("check")
        self.assertEqual(0, code, out)

    def test_the_run_records_the_exception_table_for_the_results_artifact(self) -> None:
        self.keep()
        _, git, checkout = entered_checkout(self.repo)
        args = scala_warnings.gate_run.arguments(None, ["check"], tuple(scala_warnings.COMMANDS), False)
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(0, scala_warnings.ratchet_of_gate(git, dataclasses.replace(checkout, results=os.path.join(self.repo, "results")), args))
        self.assertIn(f"exceptions={EXCEPTIONS}", self.text(os.path.join("results", BASELINE)).splitlines()[0])

    def test_without_the_row_the_same_warning_is_frozen(self) -> None:
        self.assertIn(f"wart-option-partial\t{DEMO}\t1\n", self.text(BASELINE))

    def test_more_warnings_than_the_limit_are_refused(self) -> None:
        self.keep()
        self.plant(f"warning\t{DEMO}\t30\t[wartremover:OptionPartial] Option#get is disabled")
        code, out = self.run_gate("check")
        self.assertEqual(1, code, out)
        self.assertIn(f"wart-option-partial {DEMO}", out)

    def test_fewer_warnings_than_the_limit_are_refused_until_it_is_lowered(self) -> None:
        self.keep(KEPT.replace("\t1\n", "\t2\n"))
        code, out = self.run_gate("check")
        self.assertEqual(1, code, out)
        self.assertIn(f"wart-option-partial {DEMO}", out)

    def test_a_row_whose_warning_is_gone_is_stale(self) -> None:
        self.keep()
        self.plant(drop="[wartremover:OptionPartial]")
        code, out = self.run_gate("check")
        self.assertEqual(1, code, out)
        self.assertIn("strike", out)

    def test_a_generic_reason_is_refused_by_the_tables_check_and_a_specific_one_passes(self) -> None:
        entry = config.parse(REGISTRY + self.registry_extra).table(EXCEPTIONS)
        assert entry is not None
        generic = tables.refusals(entry, f"wart-option-partial\t{DEMO}\t2026-12-25\tit is fine, needed here, kept for now\t1\n", None, [])
        self.assertTrue(any("is generic" in problem or "role" in problem for problem in generic), generic)
        self.assertEqual([], tables.refusals(entry, KEPT, None, []))

    def test_a_row_the_baseline_also_holds_is_refused(self) -> None:
        self.write(EXCEPTIONS, KEPT)
        code, out = self.run_gate("check")
        self.assertEqual(1, code, out)
        self.assertIn("both hold", out)


class Trailer(WarningsGate):
    registry_extra = "setting\tscala-warnings-trailer\tScala-warnings\n"

    def test_the_trailer_admits_a_grown_baseline_and_a_commit_without_it_does_not(self) -> None:
        self.plant("warning\tsrc/main/scala/demo/Clean.scala\t5\tunused import")
        code, out = self.run_gate("update")  # recorded, and said: a rise lands only with the trailer
        self.assertEqual(1, code, out)
        grown = self.text(BASELINE)
        self.assertIn("unused-imports\tsrc/main/scala/demo/Clean.scala\t1\n", grown)
        head = self.commit({BASELINE: grown}, "turn on more\n\nScala-warnings: freeze the rows -Wunused found")
        code, out = self.run_gate("check", f"{self.base}..{head}")
        self.assertEqual(0, code, out)
        self.plant("warning\tsrc/main/scala/demo/Clean.scala\t5\tunused import", "warning\tsrc/main/scala/demo/Clean.scala\t6\tunused import")
        self.assertEqual(1, self.run_gate("update")[0])
        bare = self.commit({BASELINE: self.text(BASELINE)}, "one more, no trailer")
        code, out = self.run_gate("check", f"{head}..{bare}")
        self.assertEqual(1, code, out)


INTRODUCTIONS = "quality/scala-warnings-introductions.tsv"
EXPLICIT = "warning\t{file}\t5\tunused explicit parameter in method f"
INTRODUCED_FILES = ("src/main/scala/demo/Clean.scala", "src/main/scala/demo/Other.scala")
INTRODUCTION_WHY = "-Wunused:explicits is newly on in the lint compile; its findings are frozen once and only fall from here on"


class Introduction(WarningsGate):
    """A kind the baseline never held is frozen once by a dated `kind` row (trailer `Warnings:`), never by a trailer setting."""
    registry_extra = (f"setting\tscala-warnings-introductions\t{INTRODUCTIONS}\n"
                      f"table\t{INTRODUCTIONS}\ttrailers=Warnings:kind\n")

    def row(self, limit: int, kind: str = "unused-explicits") -> str:
        return f"kind\t{kind}\t2026-12-27\t{INTRODUCTION_WHY}\t{limit}\n"

    def introduce(self, files: Tuple[str, ...], limit: int, message: str = "introduce\n\nWarnings: -Wunused:explicits is newly measured") -> Tuple[int, str]:
        """`files` warn, the table row added, `update` run and all committed: (the update's exit, the range's check words)."""
        self.plant(*(EXPLICIT.format(file=f) for f in files))
        self.write(INTRODUCTIONS, self.row(limit))
        updated = self.run_gate("update")[0]
        head = self.commit({BASELINE: self.text(BASELINE), INTRODUCTIONS: self.text(INTRODUCTIONS)}, message)
        code, out = self.run_gate("check", f"{self.base}..{head}")
        self.head = head
        return updated if code == 0 else code, out

    def test_an_introduction_admits_the_new_kinds_rows_once(self) -> None:
        code, out = self.introduce(INTRODUCED_FILES, 2)
        self.assertEqual(0, code, out)
        for file in INTRODUCED_FILES:
            self.assertIn(f"unused-explicits\t{file}\t1\n", self.text(BASELINE))

    def test_a_second_push_adding_rows_of_the_kind_is_refused(self) -> None:
        self.assertEqual(0, self.introduce(INTRODUCED_FILES[:1], 2)[0])
        self.plant(*(EXPLICIT.format(file=f) for f in INTRODUCED_FILES))
        updated = self.run_gate("update")[0]
        later = self.commit({BASELINE: self.text(BASELINE)}, "more\n\nWarnings: and one more")
        code, out = self.run_gate("check", f"{self.head}..{later}")
        self.assertEqual((1, 1), (updated, code), out)
        self.assertIn("GREW", out)

    def test_more_rows_than_the_introductions_limit_are_refused(self) -> None:
        code, out = self.introduce(INTRODUCED_FILES, 1)
        self.assertEqual(1, code, out)

    def test_a_kind_never_introduced_stays_refused(self) -> None:
        self.write(INTRODUCTIONS, self.row(2, kind="unused-implicits"))
        self.plant(*(EXPLICIT.format(file=f) for f in INTRODUCED_FILES))
        self.assertEqual(1, self.run_gate("update")[0])
        head = self.commit({BASELINE: self.text(BASELINE), INTRODUCTIONS: self.text(INTRODUCTIONS)}, "x\n\nWarnings: wrong kind")
        code, out = self.run_gate("check", f"{self.base}..{head}")
        self.assertEqual(1, code, out)

    def test_a_falling_row_is_accepted_after_the_introduction(self) -> None:
        self.assertEqual(0, self.introduce(INTRODUCED_FILES, 2)[0])
        self.plant(EXPLICIT.format(file=INTRODUCED_FILES[0]))
        self.assertEqual(1, self.run_gate("check")[0])  # the fall is to be recorded
        self.assertEqual(0, self.run_gate("update")[0])
        later = self.commit({BASELINE: self.text(BASELINE)}, "fall")
        code, out = self.run_gate("check", f"{self.head}..{later}")
        self.assertEqual(0, code, out)

    def test_an_introduction_row_without_its_trailer_is_refused(self) -> None:
        code, out = self.introduce(INTRODUCED_FILES, 2, "introduce with no trailer")
        self.assertEqual(1, code, out)
        self.assertIn(INTRODUCTIONS, out)


class CouldNotMeasure(WarningsGate):
    def test_no_warnings_file_is_could_not_measure(self) -> None:
        os.remove(os.path.join(self.repo, CAPTURED))
        code, out = self.run_gate("check")
        self.assertEqual(2, code, out)
        self.assertIn("no warnings file matches `target/ratchets/*.warnings.tsv`", out)

    def test_a_second_file_reading_the_same_sources_is_could_not_measure(self) -> None:
        self.write("target/ratchets/root.warnings.tsv", CAPTURE)
        code, out = self.run_gate("check")
        self.assertEqual(2, code, out)
        self.assertIn("2 sources read by two warnings files", out)

    def test_files_that_read_no_source_are_could_not_measure(self) -> None:
        self.write(CAPTURED, warnings_file(sources=()))
        code, out = self.run_gate("check")
        self.assertEqual(2, code, out)
        self.assertIn("read no source", out)

    def test_fewer_sources_than_the_floor_is_could_not_measure(self) -> None:
        self.write(CAPTURED, warnings_file(sources=(DEMO,)))
        code, out = self.run_gate("check")
        self.assertEqual(2, code, out)
        self.assertIn("expected at least 2", out)

    def test_the_listing_names_each_warning_with_its_kind(self) -> None:
        code, out = self.run_gate("warnings")
        self.assertEqual(0, code, out)
        self.assertIn(f"{DEMO}:9: [wart-option-partial] [wartremover:OptionPartial] Option#get is disabled", out)
        self.assertLess(out.index(f"{DEMO}:5:"), out.index(f"{DEMO}:10:"))  # by line, not as text


@unittest.skipUnless(sbt_lint.available(), "sbt is not installed: the export plugin runs only inside a build")
class IncrementalCompileWritesEachWarningOnce(unittest.TestCase):
    """The plugin (sbt/RatchetsExport.scala) in a real incremental lint compile. Clean and Demo use each other's inferred result
    types, so one edit of Clean's makes Zinc recompile Clean in two cycles of one compile (measured 2026-12-25: 8 compiles
    reported); Zinc then reported Clean's warning twice and the file counted it twice. Needs the network once (WartRemover)."""

    def test_a_source_recompiled_in_two_cycles_reports_its_warning_once(self) -> None:
        rows = sbt_lint.warning_rows_after_two_cycle_edit(FIXTURES, DEMO)
        self.assertEqual(["warning\t" + sbt_lint.CLEAN + "\t6\t[wartremover:Null] null is disabled"], rows)


if __name__ == "__main__":
    unittest.main()
