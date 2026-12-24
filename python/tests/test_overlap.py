"""A ROW IS FROZEN OR EXEMPTED, NEVER BOTH (overlap.py): every gate that reads a baseline and an exception table refuses a key both
hold, holds a frozen-only key and an exempt-only key, and the checker lists the overlaps of a checkout. One case set per gate."""
from __future__ import annotations

import contextlib
import dataclasses
import io
import unittest
from typing import Callable, Dict, List, Tuple

from ratchets import baseline_ratchet, design_check, overlap, py_quality
from scratch_git import ROOT, ScratchRepositoryCase, commit_all, real_files


def read_text(root: str, path: str) -> str:
    return real_files(root).read_text(path)


def library_sources() -> Dict[str, str]:
    """Each module of this library (python/ratchets/*.py), by name without the extension, its text."""
    files = real_files(ROOT)
    return {name[:-3]: files.read_text(f"python/ratchets/{name}") for name in files.list("python/ratchets", ".py")}

WHY = "bootstrap: assembles the release image from vendor scripts, one step after another with no logic to move out"
SENTENCE = "a row is frozen (debt that only falls) or exempted (accepted with a reason), not both -- delete one"


def both(baseline: str, table: str, kind: str, key: str) -> str:
    return f"{baseline} and {table} both hold {kind} {key}: {SENTENCE}"


class Sentences(unittest.TestCase):
    def test_a_key_in_both_texts_is_said_once_with_both_names(self) -> None:
        found = overlap.refusals("b.tsv", "limit\tx\t1\nx\ta\t3\nx\tb\t4\n", "t.tsv", "x\ta\t2026-12-21\twhy\t3\ny\tb\t2026-12-21\twhy\t3\n")
        self.assertEqual([both("b.tsv", "t.tsv", "x", "a")], found)

    def test_a_limit_or_floor_row_is_no_held_key(self) -> None:
        self.assertEqual([], overlap.refusals("b", "limit\tx\t1\nfloor\tb:f\t2\nscanned\tf\t3\n", "t", "limit\tx\t1\nfloor\tb:f\t2\n"))

    def test_frozen_only_and_exempt_only_hold(self) -> None:
        self.assertEqual([], overlap.refusals("b", "x\ta\t3\n", "t", "x\tb\t2026-12-21\twhy\t3\n"))
        self.assertEqual([], overlap.refusals("b", "x\ta\t3\n", "t", ""))

    def test_the_older_coupling_shape_is_read_by_its_first_two_cells(self) -> None:
        found = overlap.refusals("b", "ce\tp.q\t9\n", "t", "ce\tp.q\t9\tcore\tthe why\t2026-12-21\n")
        self.assertEqual([both("b", "t", "ce", "p.q")], found)


class EngineGates(ScratchRepositoryCase):
    """What every gate on the baseline engine (py_quality, js_quality, file_quality, shell_gate, jvm_gate quality) shares."""

    def spec(self) -> baseline_ratchet.Spec:
        return baseline_ratchet.Spec(title="X", tool="x", baseline="b.tsv", header="", hint="", update_command="update x", held_rows="rows",
                                     trailers={}, held=lambda _: True, exceptions="t.tsv")

    def test_the_engine_refuses_a_key_both_hold_and_names_the_update(self) -> None:
        self.write("b.tsv", "limit\tx\t1\nx\ta\t3\n")
        self.write("t.tsv", f"x\ta\t2026-12-21\t{WHY}\t3\n")
        self.assertEqual([both("b.tsv", "t.tsv", "x", "a")], baseline_ratchet.both_held(self.spec(), real_files(self.repo)))

    def test_the_engine_holds_frozen_only_exempt_only_and_no_table(self) -> None:
        self.write("b.tsv", "limit\tx\t1\nx\ta\t3\n")
        self.write("t.tsv", f"x\tb\t2026-12-21\t{WHY}\t3\n")
        self.assertEqual([], baseline_ratchet.both_held(self.spec(), real_files(self.repo)))
        self.write("t.tsv", "")
        self.assertEqual([], baseline_ratchet.both_held(self.spec(), real_files(self.repo)))
        self.assertEqual([], baseline_ratchet.both_held(dataclasses.replace(self.spec(), exceptions=""), real_files(self.repo)))


class ShellGate(ScratchRepositoryCase):
    BASELINE = "quality/shell-baseline.tsv"
    EXCEPTIONS = "quality/shell-exceptions.tsv"
    LONG = "#!/bin/bash\n" + ":\n" * 151
    REGISTRY = (f"floor\t{BASELINE}:shell-scripts\t2\nsetting\tshell-exceptions\t{EXCEPTIONS}\n"
                f"table\t{EXCEPTIONS}\ttrailers=Design:shell-lines;limited=yes\n")
    ROW = f"shell-lines\ta.sh\t2026-12-21\t{WHY}\t151\n"

    def gate(self, command: str) -> Tuple[int, str]:
        done = self.run_python("-m", "ratchets.shell_gate", command)
        return done.returncode, done.stdout + done.stderr

    def frozen(self) -> None:
        self.commit({"ratchets.tsv": self.REGISTRY, "a.sh": self.LONG, "b.sh": ":\n", self.EXCEPTIONS: ""}, "files")
        self.assertEqual(0, self.gate("update")[0])
        self.commit({self.BASELINE: read_text(self.repo, self.BASELINE)}, "baseline")

    def test_a_key_frozen_and_exempted_is_refused(self) -> None:
        self.frozen()
        self.commit({self.EXCEPTIONS: self.ROW}, "exempt it too")
        code, out = self.gate("check")
        self.assertEqual(1, code, out)
        self.assertIn(both(self.BASELINE, self.EXCEPTIONS, "shell-lines", "a.sh"), out)

    def test_frozen_only_is_held(self) -> None:
        self.frozen()
        self.assertEqual(0, self.gate("check")[0])

    def test_exempt_only_is_held(self) -> None:
        self.commit({"ratchets.tsv": self.REGISTRY, "a.sh": self.LONG, "b.sh": ":\n", self.EXCEPTIONS: self.ROW}, "files")
        self.assertEqual(0, self.gate("update")[0])
        self.commit({self.BASELINE: read_text(self.repo, self.BASELINE)}, "baseline")
        self.assertEqual(0, self.gate("check")[0])

    def test_update_leaves_the_key_to_the_table(self) -> None:
        self.frozen()
        self.commit({self.EXCEPTIONS: self.ROW}, "exempt it too")
        self.assertEqual(0, self.gate("update")[0])
        self.commit({self.BASELINE: read_text(self.repo, self.BASELINE)}, "recorded")
        self.assertEqual(0, self.gate("check")[0])


class JvmGate(ScratchRepositoryCase):
    QUALITY, COUPLING = "quality/baselines/jvm-quality.tsv", "quality/baselines/jvm-coupling.tsv"
    QUALITY_EXCEPTIONS, COUPLING_EXCEPTIONS = "quality/jvm-exceptions.tsv", "quality/coupling-exemptions.tsv"
    QUALITY_ROWS = "limit\tcognitive\t10\nscanned\tsources\t3\ncognitive\ta.scala:A.run\t14\n"
    COUPLING_ROWS = "limit\tnew-package-ce\t8\nce\tratchets.config\t9\n"
    REGISTRY = (f"floor\t{QUALITY}:sources\t2\nsetting\tjvm-quality-exceptions\t{QUALITY_EXCEPTIONS}\n"
                f"setting\tjvm-coupling-exceptions\t{COUPLING_EXCEPTIONS}\n"
                f"table\t{QUALITY_EXCEPTIONS}\ttrailers=Complexity:cognitive;limited=yes\n")
    QUALITY_ROW = f"cognitive\ta.scala:A.run\t2026-12-21\t{WHY}\t14\n"
    COUPLING_ROW = "ce\tratchets.config\t2026-12-21\tthe configuration root: names every area it configures, so its Ce is the areas\t9\n"

    def gate(self, command: str) -> Tuple[int, str]:
        done = self.run_python("-m", "ratchets.jvm_gate", command)
        return done.returncode, done.stdout + done.stderr

    def frozen(self) -> None:
        """Both baselines recorded with no exception row, committed; then the tables exist and are empty."""
        self.commit({"ratchets.tsv": self.REGISTRY, "target/self/quality-rows.tsv": self.QUALITY_ROWS, "target/self/coupling-rows.tsv": self.COUPLING_ROWS,
                     self.QUALITY_EXCEPTIONS: "", self.COUPLING_EXCEPTIONS: ""}, "measured")
        self.assertEqual(0, self.gate("update")[0])
        self.commit({self.QUALITY: read_text(self.repo, self.QUALITY), self.COUPLING: read_text(self.repo, self.COUPLING)}, "baselines")

    def test_a_quality_key_frozen_and_exempted_is_refused(self) -> None:
        self.frozen()
        self.commit({self.QUALITY_EXCEPTIONS: self.QUALITY_ROW}, "exempt it too")
        code, out = self.gate("check")
        self.assertEqual(1, code, out)
        self.assertIn(both(self.QUALITY, self.QUALITY_EXCEPTIONS, "cognitive", "a.scala:A.run"), out)

    def test_a_coupling_key_frozen_and_exempted_is_refused(self) -> None:
        self.frozen()
        self.assertIn("ce\tratchets.config\t9", read_text(self.repo, self.COUPLING))
        self.commit({self.COUPLING_EXCEPTIONS: self.COUPLING_ROW}, "exempt it too")
        code, out = self.gate("check")
        self.assertEqual(1, code, out)
        self.assertIn(both(self.COUPLING, self.COUPLING_EXCEPTIONS, "ce", "ratchets.config"), out)

    def test_frozen_only_is_held(self) -> None:
        self.frozen()
        self.assertEqual(0, self.gate("check")[0])

    def test_exempt_only_is_held_and_update_never_writes_the_exempted_coupling_key(self) -> None:
        self.commit({"ratchets.tsv": self.REGISTRY, "target/self/quality-rows.tsv": self.QUALITY_ROWS, "target/self/coupling-rows.tsv": self.COUPLING_ROWS,
                     self.QUALITY_EXCEPTIONS: self.QUALITY_ROW, self.COUPLING_EXCEPTIONS: self.COUPLING_ROW}, "measured")
        self.assertEqual(0, self.gate("update")[0])
        self.assertNotIn("ratchets.config", read_text(self.repo, self.COUPLING))
        self.assertNotIn("a.scala:A.run", read_text(self.repo, self.QUALITY))
        self.commit({self.QUALITY: read_text(self.repo, self.QUALITY), self.COUPLING: read_text(self.repo, self.COUPLING)}, "baselines")
        code, out = self.gate("check")
        self.assertEqual(0, code, out)


class PythonGates(ScratchRepositoryCase):
    REGISTRY = "\n".join([
        "setting\tpython-roots\tpkg", "setting\tdesign-rules\tdesign-rules.tsv", "setting\tdesign-exemptions\tquality/design-exemptions.tsv",
        "setting\tquality-baseline\tquality/py-quality-baseline.tsv", "setting\tdesign-baseline\tquality/design-baseline.tsv",
        "setting\tquality-exceptions\tquality/quality-exceptions.tsv", "table\tquality/design-exemptions.tsv\ttrailers=Design:state;limited=yes",
        "floor\tquality/py-quality-baseline.tsv:python-files\t1", "floor\tquality/design-baseline.tsv:python-files\t1", ""])
    BRANCHY = "def branchy(x):\n" + "".join(f"    if x == {i}:\n        return {i}\n" for i in range(12)) + "    return -1\n"
    STATE = "CACHE = {}\n\n\ndef put(k, v):\n    CACHE[k] = v\n"

    def setUp(self) -> None:
        super().setUp()
        for path, text in (("ratchets.tsv", self.REGISTRY), ("design-rules.tsv", ""), ("quality/design-exemptions.tsv", ""),
                           ("quality/quality-exceptions.tsv", ""), ("pkg/branchy.py", self.BRANCHY), ("pkg/state.py", self.STATE)):
            self.write(path, text)
        commit_all(self.repo, "start")

    def gate(self, main: Callable[[List[str]], int], command: str) -> Tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stderr(out), contextlib.redirect_stdout(out):
            code = main([command, "--root", self.repo])
        return code, out.getvalue()

    def rows_of(self, path: str, kind: str) -> List[str]:
        return [line.split("\t")[1] for line in read_text(self.repo, path).splitlines() if line.startswith(kind + "\t")]

    def test_a_python_quality_key_frozen_and_exempted_is_refused(self) -> None:
        self.assertEqual(0, self.gate(py_quality.main, "update")[0])
        [key] = self.rows_of("quality/py-quality-baseline.tsv", "cognitive")
        self.write("quality/quality-exceptions.tsv", f"cognitive\t{key}\t2026-12-21\t{WHY}\t{self.cognitive(key)}\n")
        commit_all(self.repo, "exempt it too")
        code, out = self.gate(py_quality.main, "check")
        self.assertEqual(1, code, out)
        self.assertIn(both("quality/py-quality-baseline.tsv", "quality/quality-exceptions.tsv", "cognitive", key), out)

    def cognitive(self, key: str) -> str:
        return next(line.split("\t")[2] for line in read_text(self.repo, "quality/py-quality-baseline.tsv").splitlines()
                    if line.startswith(f"cognitive\t{key}\t"))

    def test_a_python_quality_key_frozen_only_or_exempt_only_is_held(self) -> None:
        self.assertEqual(0, self.gate(py_quality.main, "update")[0])
        self.assertEqual(0, self.gate(py_quality.main, "check")[0])
        [key] = self.rows_of("quality/py-quality-baseline.tsv", "cognitive")
        limit = self.cognitive(key)
        self.write("quality/quality-exceptions.tsv", f"cognitive\t{key}\t2026-12-21\t{WHY}\t{limit}\n")
        self.assertEqual(0, self.gate(py_quality.main, "update")[0])
        self.assertEqual([], self.rows_of("quality/py-quality-baseline.tsv", "cognitive"))
        commit_all(self.repo, "exempt only")
        self.assertEqual(0, self.gate(py_quality.main, "check")[0])

    def test_a_design_key_frozen_and_exempted_is_refused(self) -> None:
        self.assertEqual(0, self.gate(design_check.main, "update")[0])
        [key] = self.rows_of("quality/design-baseline.tsv", "state")
        self.write("quality/design-exemptions.tsv", f"state\t{key}\t2026-12-21\t{WHY}\t1\n")
        commit_all(self.repo, "exempt it too")
        code, out = self.gate(design_check.main, "check")
        self.assertEqual(1, code, out)
        self.assertIn(both("quality/design-baseline.tsv", "quality/design-exemptions.tsv", "state", key), out)

    def test_a_design_key_frozen_only_or_exempt_only_is_held(self) -> None:
        self.assertEqual(0, self.gate(design_check.main, "update")[0])
        self.assertEqual(0, self.gate(design_check.main, "check")[0])
        [key] = self.rows_of("quality/design-baseline.tsv", "state")
        self.write("quality/design-exemptions.tsv", f"state\t{key}\t2026-12-21\t{WHY}\t1\n")
        self.assertEqual(0, self.gate(design_check.main, "update")[0])
        self.assertEqual([], self.rows_of("quality/design-baseline.tsv", "state"))
        commit_all(self.repo, "exempt only")
        self.assertEqual(0, self.gate(design_check.main, "check")[0])


class Checker(ScratchRepositoryCase):
    """`python3 -m ratchets.overlap`: the registry's pairs and any --pair, listed or refused."""

    def run_checker(self, command: str, *extra: str) -> Tuple[int, str]:
        done = self.run_python("-m", "ratchets.overlap", command, *extra)
        return done.returncode, done.stdout + done.stderr

    def test_a_consumers_own_pair_is_listed_and_refused(self) -> None:
        self.commit({"ratchets.tsv": "", "c.tsv": "limit\tce\t8\nce\tp.q\t9\nce\tp.r\t4\n", "e.tsv": "ce\tp.q\t9\tcore\tthe why\t2026-12-21\n"}, "files")
        code, out = self.run_checker("check", "--pair", "c.tsv=e.tsv")
        self.assertEqual(1, code, out)
        self.assertIn(both("c.tsv", "e.tsv", "ce", "p.q"), out)
        self.assertNotIn("p.r", out)
        self.assertIn("1 keys held both", out)
        code, out = self.run_checker("list", "--pair", "c.tsv=e.tsv")
        self.assertEqual(0, code, out)
        self.assertIn(both("c.tsv", "e.tsv", "ce", "p.q"), out)

    def test_no_pair_at_all_is_could_not_measure(self) -> None:
        self.commit({"ratchets.tsv": "setting\tdesign-baseline\t\n"}, "empty")
        code, out = self.run_checker("check", "--pair", "nonsense")
        self.assertEqual(2, code, out)

    def test_pairs_whose_tables_are_all_missing_are_could_not_measure(self) -> None:
        self.commit({"ratchets.tsv": "setting\tjvm-coupling-exceptions\tq/ex.tsv\n"}, "no tables")
        code, out = self.run_checker("check")
        self.assertEqual(2, code, out)
        self.assertIn("0 of 3 named baseline/table pairs read (0 rows)", out)

    def test_a_named_pair_whose_file_is_missing_is_could_not_measure(self) -> None:
        self.commit({"ratchets.tsv": "", "quality/design-baseline.tsv": "state\tk\t1\n", "quality/design-exemptions.tsv": f"state\tj\t2026-12-21\t{WHY}\t1\n",
                     "c.tsv": "ce\tp.q\t9\n"}, "one table missing")
        code, out = self.run_checker("list", "--pair", "c.tsv=missing.tsv")
        self.assertEqual(2, code, out)
        self.assertIn("missing.tsv", out)

    def test_what_was_read_is_reported(self) -> None:
        self.commit({"ratchets.tsv": "setting\tdesign-exemptions\tquality/design-exemptions.tsv\n", "quality/design-baseline.tsv": "state\tk\t1\n",
                     "quality/design-exemptions.tsv": f"state\tj\t2026-12-21\t{WHY}\t1\n"}, "one pair")
        code, out = self.run_checker("check")
        self.assertEqual(0, code, out)
        self.assertIn("0 keys held both frozen and exempted, 1 of 2 named baseline/table pairs read (2 rows)", out)

    def test_the_registry_pairs_are_read_without_a_pair_argument(self) -> None:
        self.commit({"ratchets.tsv": "setting\tdesign-exemptions\tquality/design-exemptions.tsv\n", "quality/design-baseline.tsv": "state\tk\t1\n", "quality/design-exemptions.tsv": f"state\tk\t2026-12-21\t{WHY}\t1\n"}, "files")
        code, out = self.run_checker("check")
        self.assertEqual(1, code, out)
        self.assertIn(both("quality/design-baseline.tsv", "quality/design-exemptions.tsv", "state", "k"), out)


class EveryPairIsRead(unittest.TestCase):
    """The drift check: every module of the library that builds a baseline-engine Spec is named here, with the call that wires its table to
    the refusal (its gate is covered above) or the reason it has none, so a new gate cannot read a baseline beside a table unrefused."""
    WITH_TABLE = {"design_check": "overlap.refusals_of_files", "file_quality": "exceptions=", "js_quality": "exceptions=",
                  "jvm_gate": "overlap.refusals_of_files", "py_quality": "exceptions=", "shell_gate": "exceptions=",
                  "concept_gate": "exceptions=", "report_gate": "exceptions="}
    NO_TABLE = {"py_types": "strict pyright debt only falls: no exceptions row admits either kind",
                "scala_warnings": "compiler and wart warnings only fall: no exceptions row admits a kind (a wart is suppressed in the code)"}

    def test_every_spec_module_is_covered_or_has_no_table(self) -> None:
        building = [name for name, text in library_sources().items() if name != "baseline_ratchet" and "baseline_ratchet.Spec(" in text]
        self.assertEqual(sorted({**self.WITH_TABLE, **self.NO_TABLE}), building)

    def test_each_covered_module_wires_its_table_to_the_refusal(self) -> None:
        sources = library_sources()
        self.assertEqual([], [name for name, wiring in self.WITH_TABLE.items() if wiring not in sources[name]])

    def test_the_engine_calls_the_refusal(self) -> None:
        self.assertIn("both_held(spec, checkout.files)", library_sources()["baseline_ratchet"])


if __name__ == "__main__":
    unittest.main()
