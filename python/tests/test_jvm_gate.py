"""THE JVM GATE (jvm_gate.py over the baseline engine), run as a tool over a scratch repository holding the rows `sbt measureSelf` writes:
what is frozen, held, refused and recorded, and a measure that did not run."""
from __future__ import annotations

import os
import unittest
from typing import Tuple

from scratch_git import ScratchRepositoryCase, scratch_git

QUALITY_ROWS = "target/self/quality-rows.tsv"
COUPLING_ROWS = "target/self/coupling-rows.tsv"
QUALITY = "quality/baselines/jvm-quality.tsv"
COUPLING = "quality/baselines/jvm-coupling.tsv"
FLOORS = f"floor\t{QUALITY}:sources\t2\n"
LIMITS = "limit\tcognitive\t10\nscanned\tsources\t3\n"
COUPLING_LIMITS = "limit\tnew-package-ce\t8\nce\tratchets.config\t0\n"


class JvmGate(ScratchRepositoryCase):
    def measured(self, quality: str, coupling: str = COUPLING_LIMITS) -> None:
        """The rows the sbt task wrote, and the registry's floors, committed."""
        self.commit({"ratchets.tsv": FLOORS, QUALITY_ROWS: quality, COUPLING_ROWS: coupling}, "measured")

    def gate(self, command: str, *more: str) -> Tuple[int, str]:
        done = self.run_python("-m", "ratchets.jvm_gate", command, *more)
        return done.returncode, done.stdout + done.stderr

    def baseline(self, path: str) -> str:
        with open(os.path.join(self.repo, path), encoding="utf-8") as handle:
            return handle.read()

    def frozen(self, quality: str) -> None:
        self.measured(quality)
        self.assertEqual(0, self.gate("update")[0])
        self.commit({QUALITY: self.baseline(QUALITY), COUPLING: self.baseline(COUPLING)}, "baselines")


class Verdicts(JvmGate):
    def test_a_key_past_a_limit_is_frozen_then_held_then_refused_when_it_rises(self) -> None:
        self.frozen(LIMITS + "cognitive\ta.scala:A.run\t14\n")
        self.assertIn("cognitive\ta.scala:A.run\t14\n", self.baseline(QUALITY))
        self.assertEqual(0, self.gate("check")[0])
        self.commit({QUALITY_ROWS: LIMITS + "cognitive\ta.scala:A.run\t15\n"}, "rise")
        code, out = self.gate("check")
        self.assertEqual(1, code, out)
        self.assertIn("cognitive a.scala:A.run: 15, past its baseline 14", out)

    def test_a_new_key_past_a_limit_is_refused(self) -> None:
        self.frozen(LIMITS)
        self.commit({QUALITY_ROWS: LIMITS + "cognitive\tb.scala:B.run\t11\n"}, "new")
        code, out = self.gate("check")
        self.assertEqual(1, code, out)
        self.assertIn("cognitive b.scala:B.run: 11, past the limit 10 (no baseline row)", out)

    def test_a_coupling_kind_with_no_limit_row_is_held_at_zero(self) -> None:
        self.frozen(LIMITS)
        self.commit({COUPLING_ROWS: COUPLING_LIMITS + "layer-violation\ta->b\t1\n"}, "up")
        code, out = self.gate("check")
        self.assertEqual(1, code, out)
        self.assertIn("layer-violation a->b", out)

    def test_a_kind_new_to_the_baseline_is_recorded_by_update_and_not_refused(self) -> None:
        """A bump that adds a kind (v0.50.0's default-collaborator): its limit row and today's sites enter the baseline in one `update`, and
        the push gate reads that as opting in, not as growth of a kind the baseline never held."""
        self.frozen(LIMITS)
        base = scratch_git(self.repo, "rev-parse", "HEAD")
        self.commit({QUALITY_ROWS: LIMITS + "limit\tnewkind\t0\nnewkind\ta.scala\t2\n"}, "bump")
        code, out = self.gate("update")
        self.assertEqual(0, code, out)
        self.commit({QUALITY: self.baseline(QUALITY)}, "record")
        self.assertIn("newkind\ta.scala\t2\n", self.baseline(QUALITY))
        code, out = self.gate("check", "--range", f"{base}..HEAD")
        self.assertEqual(0, code, out)


EXCEPTIONS = "quality/jvm-exceptions.tsv"
KEPT = "cognitive\ta.scala:A.run\t2026-12-21\tbyte-code reader: one switch over every opcode family, each arm a one-line decode\t14\n"
REGISTRY = (FLOORS + f"setting\tjvm-quality-exceptions\t{EXCEPTIONS}\n"
            f"table\t{EXCEPTIONS}\ttrailers=Complexity:cognitive;limited=yes\n")


class Exceptions(JvmGate):
    def kept(self, rows: str) -> None:
        self.commit({"ratchets.tsv": REGISTRY, EXCEPTIONS: KEPT, QUALITY_ROWS: rows, COUPLING_ROWS: COUPLING_LIMITS}, "kept")

    def test_a_kept_key_is_held_to_its_limit_and_never_reaches_the_baseline(self) -> None:
        self.kept(LIMITS + "cognitive\ta.scala:A.run\t14\n")
        self.assertEqual(0, self.gate("update")[0])
        self.assertNotIn("a.scala:A.run", self.baseline(QUALITY))
        self.assertEqual(0, self.gate("check")[0])

    def test_a_kept_key_rising_past_its_limit_is_refused(self) -> None:
        self.kept(LIMITS + "cognitive\ta.scala:A.run\t14\n")
        self.assertEqual(0, self.gate("update")[0])
        self.commit({QUALITY: self.baseline(QUALITY), COUPLING: self.baseline(COUPLING)}, "baselines")
        self.commit({QUALITY_ROWS: LIMITS + "cognitive\ta.scala:A.run\t15\n"}, "rise")
        code, out = self.gate("check")
        self.assertEqual(1, code, out)
        self.assertIn("a.scala:A.run", out)


SUPPRESS_EXCEPTIONS = "quality/suppress-warnings-exceptions.tsv"
SUPPRESS_REGISTRY = (REGISTRY + f"setting\tsuppress-warnings-exceptions\t{SUPPRESS_EXCEPTIONS}\n"
                     f"table\t{SUPPRESS_EXCEPTIONS}\ttrailers=Design:suppress-warnings;limited=yes;key.suppress-warnings=source\n")
SUPPRESS_WHY = "compat copy: imports the old and the new package at once, so -Werror turns the unused one into a main-compile error"
SUPPRESS_LIMITS = LIMITS + "limit\tsuppress-warnings\t0\n"


def suppress_row(why: str = SUPPRESS_WHY, limit: int = 2) -> str:
    return f"suppress-warnings\ta/Compat.scala\t2026-12-25\t{why}\t{limit}\n"


class SuppressWarningsExceptions(JvmGate):
    """The second table of the quality rows, `suppress-warnings-exceptions`: an annotation a fatal-warnings compile needs, held to the file's count."""
    GENERAL = "cognitive\ta.scala:A.run\t14\n"
    COMPAT = "suppress-warnings\ta/Compat.scala\t2\n"

    def kept(self, table: str = "") -> None:
        """Both tables committed over a measure at both limits, recorded: the baseline holds neither kept key."""
        self.commit({"ratchets.tsv": SUPPRESS_REGISTRY, EXCEPTIONS: KEPT, SUPPRESS_EXCEPTIONS: table or suppress_row(),
                     QUALITY_ROWS: SUPPRESS_LIMITS + self.GENERAL + self.COMPAT, COUPLING_ROWS: COUPLING_LIMITS}, "kept")
        self.assertEqual(0, self.gate("update")[0])
        self.commit({QUALITY: self.baseline(QUALITY), COUPLING: self.baseline(COUPLING)}, "baselines")

    def measure(self, rows: str) -> Tuple[int, str]:
        self.commit({QUALITY_ROWS: SUPPRESS_LIMITS + rows}, "measure")
        return self.gate("check")

    def tables(self) -> Tuple[int, str]:
        done = self.run_python("-m", "ratchets.tables", "check", "--table", SUPPRESS_EXCEPTIONS)
        return done.returncode, done.stdout + done.stderr

    def test_a_file_within_its_limit_is_kept_and_never_reaches_the_baseline(self) -> None:
        self.kept()
        self.assertNotIn("a/Compat.scala", self.baseline(QUALITY))
        code, out = self.gate("check")
        self.assertEqual(0, code, out)

    def test_a_file_above_its_limit_is_refused(self) -> None:
        self.kept()
        code, out = self.measure(self.GENERAL + "suppress-warnings\ta/Compat.scala\t3\n")
        self.assertEqual(1, code, out)
        self.assertIn("suppress-warnings a/Compat.scala: 3, past its exemption's limit 2", out)

    def test_a_file_below_its_limit_is_stale_until_the_limit_is_lowered(self) -> None:
        self.kept()
        code, out = self.measure(self.GENERAL + "suppress-warnings\ta/Compat.scala\t1\n")
        self.assertEqual(1, code, out)
        self.assertIn("suppress-warnings a/Compat.scala: fell to 1, below its exemption's limit 2", out)

    def test_a_file_the_measure_no_longer_holds_is_stale_until_its_row_is_struck(self) -> None:
        self.kept()
        code, out = self.measure(self.GENERAL)
        self.assertEqual(1, code, out)
        self.assertIn("suppress-warnings a/Compat.scala: within its rule now (or gone): strike its exemption", out)

    def test_the_general_table_still_holds_its_own_rows_beside_it(self) -> None:
        self.kept()
        code, out = self.measure("cognitive\ta.scala:A.run\t15\n" + self.COMPAT)
        self.assertEqual(1, code, out)
        self.assertIn("cognitive a.scala:A.run: 15, past its exemption's limit 14", out)
        self.assertNotIn("suppress-warnings a/Compat.scala:", out)

    def test_a_key_both_the_baseline_and_the_table_hold_is_refused(self) -> None:
        self.kept()
        self.commit({QUALITY: self.baseline(QUALITY) + self.COMPAT}, "both")
        code, out = self.gate("check")
        self.assertEqual(1, code, out)
        self.assertIn("jvm-quality.tsv and quality/suppress-warnings-exceptions.tsv both hold suppress-warnings a/Compat.scala", out)

    def test_a_generic_why_is_refused_by_the_tables_check(self) -> None:
        self.kept(suppress_row("compat copy: the annotation is needed for now"))
        code, out = self.tables()
        self.assertEqual(1, code, out)
        self.assertIn("`needed` is generic", out)

    def test_a_specific_why_passes_the_tables_check(self) -> None:
        self.kept()
        code, out = self.tables()
        self.assertEqual(0, code, out)


class NoMeasure(JvmGate):
    def test_missing_rows_are_could_not_measure(self) -> None:
        self.commit({"ratchets.tsv": FLOORS, "README": "x\n"}, "no rows")
        code, out = self.gate("check")
        self.assertEqual(2, code, out)
        self.assertIn("run `sbt measureSelf`", out)

    def test_fewer_sources_than_the_floor_is_could_not_measure(self) -> None:
        self.frozen(LIMITS)
        self.commit({QUALITY_ROWS: "limit\tcognitive\t10\nscanned\tsources\t1\n"}, "thin")
        code, out = self.gate("check")
        self.assertEqual(2, code, out)


if __name__ == "__main__":
    unittest.main()
