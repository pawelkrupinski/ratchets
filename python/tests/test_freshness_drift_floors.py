"""The could-not-measure checks: freshness (rows older than an input are another tree's: exit 2), the baseline drift check
(a derived baseline equals its update; every baseline file is classified) and the vacuity floors (a thin measurement is
neither judged nor recorded: exit 2)."""
from __future__ import annotations

import contextlib
import io
import os
import tempfile
import unittest
from typing import Callable, Dict, Sequence, Tuple, TypeVar

from ratchets import baseline_ratchet, config, drift, floors, freshness, tool_git
from scratch_git import commit_all, real_checkout, real_files, scratch_repo

RULES = {"suffix": (".scala",), "prefix": ("project/",), "path": ("tables/layers.tsv",)}

T = TypeVar("T")


def write(root: str, path: str, text: str, mtime: float) -> None:
    full = os.path.join(root, path)
    os.makedirs(os.path.dirname(full) or root, exist_ok=True)
    with open(full, "w", encoding="utf-8") as f:
        f.write(text)
    os.utime(full, (mtime, mtime))
    os.utime(os.path.dirname(full), (mtime, mtime))


def quiet(call: Callable[[], T]) -> Tuple[T, str]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        result = call()
    return result, out.getvalue()


class FreshnessTest(unittest.TestCase):
    def setUp(self) -> None:
        self.root = tempfile.mkdtemp(prefix="ratchets-fresh-")
        scratch_repo(self.root)
        write(self.root, "a/src/A.scala", "class A\n", 1000)
        write(self.root, "tables/layers.tsv", "layer\n", 1000)
        write(self.root, "README.md", "doc\n", 1000)
        write(self.root, "target/rows.tsv", "x\ty\t1\n", 2000)
        os.utime(self.root, (1000, 1000))
        self.files, self.git = real_files(self.root), tool_git.Git.here(self.root)

    def check(self) -> Tuple[int, str]:
        return quiet(lambda: freshness.check(self.files, self.git, ["target/rows.tsv"], RULES))

    def test_rows_measured_after_every_input_are_fresh(self) -> None:
        code, said = self.check()
        self.assertEqual(0, code, said)
        self.assertIn("1 files fresh against 2 inputs", said)

    def test_a_source_edited_after_the_measurement_makes_them_stale(self) -> None:
        write(self.root, "a/src/A.scala", "class A2\n", 3000)
        code, said = self.check()
        self.assertEqual(2, code)
        self.assertIn("target/rows.tsv is STALE: a/src", said)

    def test_a_named_table_changed_after_the_measurement_makes_them_stale_and_a_doc_does_not(self) -> None:
        write(self.root, "README.md", "more\n", 3000)
        self.assertEqual(0, self.check()[0])
        write(self.root, "tables/layers.tsv", "layer2\n", 3000)
        self.assertEqual(2, self.check()[0])

    def test_a_missing_measured_file_or_no_input_rows_cannot_be_judged(self) -> None:
        self.assertEqual(2, quiet(lambda: freshness.check(self.files, self.git, ["target/none.tsv"], RULES))[0])
        code, said = quiet(lambda: freshness.check(self.files, self.git, ["target/rows.tsv"], {"suffix": (), "prefix": (), "path": ()}))
        self.assertEqual(2, code)
        self.assertIn("names no measurement input", said)

    def test_a_tree_with_no_input_cannot_be_judged(self) -> None:
        code, said = quiet(lambda: freshness.check(self.files, self.git, ["target/rows.tsv"], {"suffix": (".kt",), "prefix": (), "path": ()}))
        self.assertEqual(2, code)
        self.assertIn("no measurement input found", said)


def spec(baseline: str) -> baseline_ratchet.Spec:
    return baseline_ratchet.Spec(title="T", tool="t", baseline=baseline, header="# t", hint="fix", update_command="t --update",
                                 held_rows="rows", trailers={"Complexity": ("cognitive",)}, held=lambda _: True)


class DriftTest(unittest.TestCase):
    def setUp(self) -> None:
        self.old = os.getcwd()
        self.root = tempfile.mkdtemp(prefix="ratchets-drift-")
        os.chdir(self.root)
        self.addCleanup(os.chdir, self.old)
        scratch_repo(self.root)
        self.files, self.repo = real_files(self.root), real_checkout(self.root).repo
        os.makedirs("baselines")
        self.spec = spec("baselines/complexity.tsv")
        self.measured = {("limit", "cognitive"): 10.0, ("cognitive", "a.py:f"): 12.0, ("cognitive", "a.py:g"): 3.0}
        self.write(drift.expected_text(self.spec, self.measured, self.files))
        with open("baselines/layers.tsv", "w") as f:
            f.write("hand\n")
        self.base = commit_all(self.root, "base")
        self.registry = config.parse("setting\tbaselines-dir\tbaselines\ndrift-exempt\tlayers.tsv\tthe owner's layering decision\n")

    def write(self, text: str) -> None:
        with open(self.spec.baseline, "w") as f:
            f.write(text)

    def check(self, measured: Dict[Tuple[str, str], float], ranges: Sequence[str] = ()) -> Tuple[int, str]:
        family = drift.spec_family(self.spec)
        return quiet(lambda: drift.check({family: drift.expected_text(self.spec, measured, self.files)}, self.registry, list(ranges), self.files, self.repo))

    def test_a_baseline_as_update_writes_it_passes_and_the_hand_written_file_is_said(self) -> None:
        code, said = self.check(self.measured)
        self.assertEqual(0, code, said)
        self.assertIn("baselines/layers.tsv not compared: the owner's layering decision", said)

    def test_an_unrecorded_fall_and_a_stale_high_row_are_told_apart_by_the_range(self) -> None:
        fell = {**self.measured, ("cognitive", "a.py:f"): 11.0}
        code, said = self.check(fell, [f"{self.base}..HEAD"])
        self.assertEqual(1, code)
        self.assertIn("UNRECORDED FALL: cognitive a.py:f committed 12, measured 11", said)
        self.assertIn("Fix: run t --update", said)
        self.write(drift.expected_text(self.spec, {**self.measured, ("cognitive", "a.py:f"): 14.0}, self.files))
        commit_all(self.root, "hand edit")
        code, said = self.check(self.measured, [f"{self.base}..HEAD"])
        self.assertEqual(1, code)
        self.assertIn("STALE-HIGH", said)

    def test_a_row_below_the_measurement_and_a_row_not_recorded_fail(self) -> None:
        code, said = self.check({**self.measured, ("cognitive", "a.py:f"): 13.0, ("cognitive", "b.py:h"): 11.0})
        self.assertEqual(1, code)
        self.assertIn("BELOW THE MEASUREMENT: cognitive a.py:f committed 12, measured 13", said)
        self.assertIn("NOT RECORDED: cognitive b.py:h measured 11", said)

    def test_the_same_rows_in_another_text_fail(self) -> None:
        self.write(drift.expected_text(self.spec, self.measured, self.files) + "# a comment\n")
        code, said = self.check(self.measured)
        self.assertEqual(1, code)
        self.assertIn("the rows are equal but the text is not", said)

    def test_a_baseline_file_neither_derived_nor_exempt_fails(self) -> None:
        with open("baselines/stray.tsv", "w") as f:
            f.write("x\n")
        code, said = self.check(self.measured)
        self.assertEqual(1, code)
        self.assertIn("NEITHER DERIVED NOR EXEMPT", said)
        self.assertIn("  - stray.tsv", said)

    def test_an_unreadable_range_or_no_family_cannot_be_judged(self) -> None:
        with self.assertRaises(Exception):
            self.check(self.measured, ["0123456789abcdef0123456789abcdef01234567..HEAD"])
        with self.assertRaises(ValueError):
            drift.check({}, self.registry, [], self.files, self.repo)


class FloorsTest(unittest.TestCase):
    REGISTRY = config.parse("floor\tb/q.tsv:sources\t100\nshare-floor\tb/q.tsv:ce\t0.5\nfloor\tb/other.tsv:sources\t9999\n")

    def test_a_measure_past_its_floors_is_judged(self) -> None:
        current = {("scanned", "sources"): 150.0, ("ce", "p1"): 1.0, ("ce", "p2"): 1.0}
        self.assertIsNone(floors.vacuity("b/q.tsv", current, {("ce", "p1"): 1.0, ("ce", "p2"): 1.0, ("ce", "p3"): 1.0},
                                         self.REGISTRY))

    def test_too_few_sources_no_scanned_row_or_too_few_rows_is_vacuous(self) -> None:
        base = {("ce", f"p{n}"): 1.0 for n in range(4)}
        self.assertIn("read 10 sources, expected at least 100",
                      floors.vacuity("b/q.tsv", {("scanned", "sources"): 10.0, **base}, base, self.REGISTRY) or "")
        self.assertIn("no `scanned<TAB>sources<TAB>N` row", floors.vacuity("b/q.tsv", base, base, self.REGISTRY) or "")
        self.assertIn("holds 1 `ce` rows against the baseline's 4",
                      floors.vacuity("b/q.tsv", {("scanned", "sources"): 500.0, ("ce", "p0"): 1.0}, base, self.REGISTRY) or "")

    def test_a_ratchet_with_no_floor_rows_has_none(self) -> None:
        self.assertIsNone(floors.vacuity("b/none.tsv", {}, {}, self.REGISTRY))

    def test_the_engine_neither_judges_nor_records_a_vacuous_measurement(self) -> None:
        old = os.getcwd()
        root = tempfile.mkdtemp(prefix="ratchets-floor-")
        os.chdir(root)
        self.addCleanup(os.chdir, old)
        with open("ratchets.tsv", "w") as f:
            f.write("floor\tbase.tsv:sources\t100\n")
        s = spec("base.tsv")
        checkout = real_checkout(root, config.load(real_files(root), root, {}))
        with open("base.tsv", "w") as f:
            f.write("limit\tcognitive\t10\ncognitive\ta.py:f\t12\n")
        with open("rows.tsv", "w") as f:
            f.write("scanned\tsources\t3\nlimit\tcognitive\t10\n")
        for command in ("check", "update"):
            code, said = quiet(lambda: baseline_ratchet.run(s, command, "rows.tsv", [], checkout))
            self.assertEqual(2, code, said)
            self.assertIn("could not measure: the measure read 3 sources", said)
        with open("base.tsv") as f:
            self.assertIn("a.py:f", f.read())  # update wrote nothing
        with open("rows.tsv", "w") as f:
            f.write("scanned\tsources\t300\nlimit\tcognitive\t10\ncognitive\ta.py:f\t12\n")
        code, said = quiet(lambda: baseline_ratchet.run(s, "check", "rows.tsv", [], checkout))
        self.assertEqual(0, code, said)


if __name__ == "__main__":
    unittest.main()
