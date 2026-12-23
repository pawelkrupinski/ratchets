"""The parity harness: its decisions (parity.py) as unit cases, and its run (parity_run.py) end to end over a scratch
consumer whose two judges are small scripts, each proven able to go red: a changed line, a changed verdict, a changed update."""
from __future__ import annotations

import os
import unittest
from typing import List, Tuple

from ratchets import config, design_check, frame_text, parity, py_quality
from ratchets.parity import Difference, Verdict
from scratch_git import ScratchRepositoryCase

WHY = "intended change 6: the exemptions table moves to the five-column format, rows only fall"


class RowDifferenceTest(unittest.TestCase):
    def test_identical_trees_differ_nowhere_whatever_the_order(self) -> None:
        self.assertEqual([], parity.row_differences({"a.tsv": "x\ny\n"}, {"a.tsv": "y\nx\n"}))

    def test_a_changed_line_is_one_line_each_side(self) -> None:
        found = parity.row_differences({"a.tsv": "x\ny\n"}, {"a.tsv": "x\nz\n"})
        self.assertEqual([Difference("a.tsv", "-", "y"), Difference("a.tsv", "+", "z")], found)

    def test_a_repeated_line_is_counted(self) -> None:
        found = parity.row_differences({"a.tsv": "x\nx\n"}, {"a.tsv": "x\n"})
        self.assertEqual([Difference("a.tsv", "-", "x")], found)

    def test_a_file_only_one_side_wrote_is_a_difference(self) -> None:
        found = parity.row_differences({"a.tsv": "x\n"}, {"a.tsv": "x\n", "b.tsv": "q\n"})
        self.assertEqual([Difference("b.tsv", "+", parity.ABSENT), Difference("b.tsv", "+", "q")], found)

    def test_scanned_counts_only_count_unless_ignored(self) -> None:
        before, after = {"a.tsv": "scanned\tfiles\t40\n"}, {"a.tsv": "scanned\tfiles\t41\n"}
        self.assertEqual(2, len(parity.row_differences(before, after)))
        self.assertEqual([], parity.row_differences(before, after, ignore_scanned=True))


class ExpectedDiffTest(unittest.TestCase):
    def test_an_allowed_difference_is_not_refused_and_an_absent_one_is_stale(self) -> None:
        allowed = parity.parse_allowed(f"a.tsv\t+\tz\t{WHY}\nb.tsv\t-\tgone\t{WHY}\n")
        refused, stale = parity.unexpected([Difference("a.tsv", "+", "z"), Difference("a.tsv", "-", "y")], allowed)
        self.assertEqual([Difference("a.tsv", "-", "y")], refused)
        self.assertEqual(["b.tsv"], [a.file for a in stale])

    def test_a_measured_row_with_tabs_of_its_own_is_the_line(self) -> None:
        allowed = parity.parse_allowed(f"a.tsv\t-\tscanned\tfiles\t40\t{WHY}\n")
        self.assertEqual(("scanned\tfiles\t40", WHY), (allowed[0].line, allowed[0].why))

    def test_a_generic_why_is_refused(self) -> None:
        with self.assertRaisesRegex(ValueError, "no specific reason"):
            parity.parse_allowed("a.tsv\t+\tz\ttemporary for now\n")

    def test_a_malformed_row_is_refused(self) -> None:
        with self.assertRaisesRegex(ValueError, "want"):
            parity.parse_allowed("a.tsv\t*\tz\twhy\n")

    def test_comments_and_blank_lines_are_skipped(self) -> None:
        self.assertEqual([], parity.parse_allowed("# note\n\n"))


class VerdictTest(unittest.TestCase):
    def test_blank_lines_and_trailing_spaces_are_no_difference(self) -> None:
        self.assertEqual(Verdict.of(1, "refused a  \n\n", ""), Verdict.of(1, "refused a\n", ""))

    def test_a_different_exit_code_or_line_is_a_mismatch(self) -> None:
        before = {"r1": Verdict.of(1, "refused a\n", ""), "r2": Verdict.of(0, "", "")}
        after = {"r1": Verdict.of(1, "refused b\n", ""), "r2": Verdict.of(1, "", "")}
        self.assertEqual(["r1", "r2"], [m.name for m in parity.mismatches(before, after)])
        self.assertIn("- refused a", str(parity.mismatches(before, after)[0]))

    def test_a_fixture_the_before_judge_does_not_refuse_is_vacuous(self) -> None:
        fixtures = parity.parse_fixtures("bad\tA..B\trefused\nok\tC..D\theld\n")
        before = {"bad": Verdict.of(0, "", ""), "ok": Verdict.of(0, "", "")}
        self.assertEqual(1, len(parity.vacuous_fixtures(fixtures, before)))

    def test_a_malformed_fixture_row_is_refused(self) -> None:
        with self.assertRaisesRegex(ValueError, "want"):
            parity.parse_fixtures("bad\tA..B\tmaybe\n")

    def test_replay_names_the_newest_count_ranges(self) -> None:
        self.assertEqual({"aaaaaaaa": "aaaaaaaa1^..aaaaaaaa1"}, parity.replay_names(1, ["aaaaaaaa1", "bbbbbbbb2"]))


DECLARED = parity.parse_allowed(
    f"design-baseline.tsv\t+\teffect\ta.py:f\t3\t{WHY}\ndesign-baseline.tsv\t-\tlimit\tfanout\t9\t{WHY}\n")


def said(code: int, *lines: str) -> Verdict:
    return Verdict.of(code, "".join(f"{line}\n" for line in lines), "")


class DeclaredKeyTest(unittest.TestCase):
    def left(self, before: Verdict, after: Verdict) -> List[str]:
        return parity.unexplained_mismatches(parity.mismatches({"r": before}, {"r": after}), DECLARED)

    def test_the_key_of_a_declared_row_is_its_kind_and_key_cells(self) -> None:
        self.assertEqual({("effect", "a.py:f"), ("limit", "fanout")}, parity.declared_keys(DECLARED))

    def test_a_file_absent_difference_declares_no_key(self) -> None:
        absent = parity.parse_allowed(f"a.tsv\t+\t{parity.ABSENT}\t{WHY}\n")
        self.assertEqual(set(), parity.declared_keys(absent))

    def test_a_key_is_named_as_whole_words_in_every_shape_the_gate_prints(self) -> None:
        key = ("effect", "a.py:f")
        for line in ("+   - effect a.py:f: 3, past its baseline 2", "+   - effect a.py:f new at 3", "+   - effect a.py:f 3 -> gone",
                     "+   - effect a.py:f raised 2 -> 3", "+ effect a.py:f"):
            self.assertTrue(parity.names_key(line, key), line)
        for line in ("+   - effect a.py:f2 new at 3", "+   - effect a.py:fx: 3", "+   - effect a.py new at 3",
                     "+   - effect xa.py:f new at 3", "+   - mixed a.py:f new at 3", "+   - effect a.py:f.g new at 3"):
            self.assertFalse(parity.names_key(line, key), line)

    def test_only_declared_keys_differing_is_explained_even_with_an_exit_change(self) -> None:
        self.assertEqual([], self.left(said(0), said(1, "  - effect a.py:f new at 3", "  - limit fanout raised 9 -> 10")))

    def test_an_undeclared_key_stays_red_and_is_named(self) -> None:
        left = self.left(said(0), said(1, "  - effect a.py:f new at 3", "  - effect b.py:g new at 3"))
        self.assertEqual(1, len(left))
        self.assertIn("+   - effect b.py:g new at 3  (names no declared key)", left[0])

    def test_a_line_naming_no_key_stays_red(self) -> None:
        left = self.left(said(0), said(1, "THE DESIGN BASELINE GREW in x", "  - effect a.py:f new at 3"))
        self.assertIn("+ THE DESIGN BASELINE GREW in x  (names no declared key)", left[0])

    def test_an_unrelated_gates_changed_output_stays_red(self) -> None:
        left = self.left(said(1, "naming: ok", "  - effect a.py:f 3 -> gone"), said(1, "naming: 2 findings", "  - effect a.py:f new at 3"))
        self.assertEqual(2, left[0].count("names no declared key"))

    def test_an_exit_change_with_no_differing_line_stays_red(self) -> None:
        self.assertIn("exit 0 -> 1 with no differing line", self.left(said(0, "x"), said(1, "x"))[0])

    def test_a_judge_that_could_not_judge_is_no_declared_difference(self) -> None:
        # exit 2 is "could not measure": a line naming a declared key beside it (an error message quoting the row) explains nothing
        left = self.left(said(0), said(2, "  - effect a.py:f new at 3"))
        self.assertIn("exit 0 -> 2: a judge that could not judge (2) is no declared difference", " ".join(left))
        self.assertIn("exit 2 -> 0: a judge that could not judge (2) is no declared difference",
                      " ".join(self.left(said(2, "  - effect a.py:f 3 -> gone"), said(0))))


DESIGN_SUMMARY = "design rules: within quality/design-baseline.tsv (0 rows past a general rule)"
DESIGN_HEADER = "DESIGN RULES GREW past quality/design-baseline.tsv:"
DESIGN_ADVICE = f"  {design_check.spec_for(config.Config()).hint}"
PY_SUMMARY = "py quality: within quality/py-quality-baseline.tsv (3 held rows past a limit; self-tests not held)"
PY_HEADER = "PYTHON QUALITY GREW past quality/py-quality-baseline.tsv:"
PY_ADVICE = f"  {py_quality.spec_for(config.Config()).hint}"


class FrameLineTest(unittest.TestCase):
    """A range that flips a gate from held to refused also changes the gate's keyless frame: its summary turns into a header
    over the rows and the advice under them, as the library's gates print them. Such a line is explained only by keyed rows
    of the SAME gate in the same difference, every one of them declared."""

    def left(self, before: Verdict, after: Verdict) -> List[str]:
        return parity.unexplained_mismatches(parity.mismatches({"r": before}, {"r": after}), DECLARED)

    def red(self, before: Verdict, after: Verdict) -> str:
        """The one mismatch, which must stay unexplained, with its UNEXPLAINED lines."""
        left = self.left(before, after)
        self.assertEqual(1, len(left), "the difference was accepted")
        return left[0]

    def flip(self, *rows: str) -> Tuple[Verdict, Verdict]:
        return said(0, DESIGN_SUMMARY), said(1, DESIGN_HEADER, *(f"  - {r}" for r in rows), DESIGN_ADVICE)

    def test_a_flip_whose_every_row_is_declared_is_explained(self) -> None:
        self.assertEqual([], self.left(*self.flip("effect a.py:f: 3, past its baseline 2", "limit fanout raised 9 -> 10")))

    def test_a_flip_with_one_undeclared_row_leaves_the_row_and_the_frame_red(self) -> None:
        left = self.red(*self.flip("effect a.py:f: 3, past its baseline 2", "effect b.py:g: 3, past its baseline 2"))
        for line in (f"- {DESIGN_SUMMARY}", f"+ {DESIGN_HEADER}", "+   - effect b.py:g: 3", f"+ {DESIGN_ADVICE}"):
            self.assertIn(f"UNEXPLAINED {line}", left)

    def test_frame_lines_with_no_keyed_row_stay_red(self) -> None:
        left = self.red(said(0, DESIGN_SUMMARY), said(1, DESIGN_HEADER, DESIGN_ADVICE))
        self.assertEqual(3, left.count("names no declared key"), left)

    def test_a_frame_line_of_another_gate_than_the_declared_rows_stays_red(self) -> None:
        left = self.red(said(0, PY_SUMMARY, DESIGN_SUMMARY),
                        said(1, PY_HEADER, PY_ADVICE, DESIGN_HEADER, "  - effect a.py:f: 3, past its baseline 2", DESIGN_ADVICE))
        self.assertEqual(3, left.count("names no declared key"), left)
        for line in (f"- {PY_SUMMARY}", f"+ {PY_HEADER}", f"+ {PY_ADVICE}"):
            self.assertIn(f"UNEXPLAINED {line}", left)

    def test_a_declared_row_under_another_gates_header_explains_no_design_frame(self) -> None:
        left = self.red(said(0, DESIGN_SUMMARY), said(1, PY_HEADER, "  - effect a.py:f: 3, past its baseline 2", PY_ADVICE,
                                                    DESIGN_HEADER, DESIGN_ADVICE))
        self.assertEqual(3, left.count("names no declared key"), left)
        self.assertNotIn(PY_HEADER, left.split("UNEXPLAINED", 1)[1])

    def test_a_keyless_line_no_gate_prints_stays_red_beside_a_declared_flip(self) -> None:
        row = "  - effect a.py:f: 3, past its baseline 2"
        for extra in ("DESIGN RULES: 2 rows past a rule", "  Rename it.", "naming: 2 findings", "design rules: within x (2 rows)"):
            for after in ((DESIGN_HEADER, row, DESIGN_ADVICE, extra), (DESIGN_HEADER, row, extra)):  # after the block, closing it
                left = self.red(said(0, DESIGN_SUMMARY), said(1, *after))
                self.assertEqual(1, left.count("names no declared key"), (after, left))
                self.assertIn(f"UNEXPLAINED + {extra}", left)

    def test_a_row_printed_after_the_gates_advice_is_not_the_gates(self) -> None:
        left = self.red(said(0, DESIGN_SUMMARY), said(1, DESIGN_HEADER, DESIGN_ADVICE, "  - effect a.py:f: 3, past its baseline 2"))
        self.assertEqual(3, left.count("names no declared key"), left)


class UpdateDifferenceTest(unittest.TestCase):
    def test_equal_bytes_agree_and_each_kind_of_difference_is_named(self) -> None:
        self.assertEqual([], parity.update_differences({"a": b"1"}, {"a": b"1"}))
        found = parity.update_differences({"a": b"1", "b": None, "c": b"x"}, {"a": b"2", "b": b"1", "c": None})
        self.assertEqual(["a: the two updates wrote different bytes", "b: only the library's update wrote it",
                          "c: only the consumer's update wrote it"], found)


DESIGN = design_check.spec_for(config.Config())
WROTE = frame_text.WROTE.format(tool=DESIGN.tool, baseline=DESIGN.baseline)
REFUSING = frame_text.REFUSED_RISE.format(tool=DESIGN.tool, kinds="effect, fanout")
RISES = frame_text.RISES_RECORDED.format(tool=DESIGN.tool, baseline=DESIGN.baseline, rows=1)
OLD_BASELINE = b"# design baseline\nlimit\teffect\t5\neffect\tc.py:h\t2\n"
DECLARED_BASELINE = b"# design baseline\nlimit\teffect\t5\neffect\ta.py:f\t3\neffect\tc.py:h\t2\n"


class UpdateRuleTest(unittest.TestCase):
    """`updates --expected`: a measure-changing release may make the two updates write other baseline rows and exit apart,
    but only through the declared rows (DECLARED: `effect a.py:f`, `limit fanout`)."""

    def left(self, before: Verdict, after: Verdict, mine: bytes = OLD_BASELINE, theirs: bytes = OLD_BASELINE) -> List[str]:
        keys = parity.declared_keys(DECLARED)
        return (parity.unexplained_update(parity.Mismatch("the update", before, after), keys)
                + parity.unexplained_baselines({"b.tsv": mine}, {"b.tsv": theirs}, keys))

    def test_a_declared_rise_the_library_records_passes_with_its_exit_1(self) -> None:
        self.assertEqual([], self.left(said(0, WROTE), said(1, WROTE, RISES, "  - effect a.py:f new at 3"),
                                       theirs=DECLARED_BASELINE))

    def test_a_declared_rise_the_library_refuses_to_record_passes_with_its_exit_1(self) -> None:
        self.assertEqual([], self.left(said(0, WROTE), said(1, REFUSING, "  - effect a.py:f new at 3")))

    def test_an_undeclared_baseline_row_fails_and_is_named(self) -> None:
        theirs = DECLARED_BASELINE.replace(b"effect\tc.py:h\t2", b"effect\tc.py:h\t4")
        left = self.left(said(0, WROTE), said(0, WROTE), theirs=theirs)
        self.assertEqual(["b.tsv: - effect\tc.py:h\t2  (no declared row)", "b.tsv: + effect\tc.py:h\t4  (no declared row)"], left)

    def test_an_exit_change_with_no_row_difference_fails(self) -> None:
        self.assertIn("exit 0 -> 1 with no differing line", " ".join(self.left(said(0, WROTE), said(1, WROTE))))

    def test_an_exit_change_whose_refusal_names_only_its_frame_fails(self) -> None:
        left = self.left(said(0, WROTE), said(1, REFUSING))
        self.assertTrue(any("names no declared key" in line for line in left), left)
        self.assertTrue(any("names no declared row" in line for line in left), left)

    def test_a_refusal_naming_an_undeclared_key_fails_naming_it(self) -> None:
        left = self.left(said(0, WROTE), said(1, REFUSING, "  - effect a.py:f new at 3", "  - effect b.py:g new at 3"))
        self.assertIn("+   - effect b.py:g new at 3  (names no declared key)", left)

    def test_an_exit_other_than_a_refusal_beside_a_success_fails(self) -> None:
        left = self.left(said(0, WROTE), said(2, "design rules: could not measure: effect a.py:f"))
        self.assertTrue(any("exit 0 -> 2" in line for line in left), left)

    def test_a_non_row_baseline_difference_fails(self) -> None:
        for theirs, named in ((DECLARED_BASELINE.replace(b"# design", b"# Design"), "+ # Design baseline"),
                              (b"limit\teffect\t5\n# design baseline\neffect\tc.py:h\t2\n", "order or line endings"),
                              (OLD_BASELINE.replace(b"\n", b"\r\n"), "order or line endings"),
                              (OLD_BASELINE + b"\n", "b.tsv: +   (no declared row)"),
                              (OLD_BASELINE.replace(b"effect\t5", b"effect  5"), "+ limit\teffect  5"),
                              (b"\xff" + OLD_BASELINE, "not UTF-8 text")):
            left = self.left(said(0, WROTE), said(0, WROTE), theirs=theirs)
            self.assertTrue(left and all(line.startswith("b.tsv: ") for line in left), (theirs, left))
            self.assertIn(named, " ".join(left), theirs)

    def test_a_baseline_only_one_update_wrote_fails(self) -> None:
        keys = parity.declared_keys(DECLARED)
        self.assertEqual(["b.tsv: only the library's update wrote it"],
                         parity.unexplained_baselines({"b.tsv": None}, {"b.tsv": DECLARED_BASELINE}, keys))

    def test_identical_updates_leave_nothing(self) -> None:
        self.assertEqual([], self.left(said(1, REFUSING, "  - effect b.py:g new at 3"), said(1, "other words")))


OLD_JUDGE = """import subprocess, sys
head = sys.argv[1].split("..")[1]
subject = subprocess.run(["git", "log", "-1", "--format=%s", head], capture_output=True, text=True).stdout.strip()
if subject.startswith("bad"):
    print("refused: " + subject)
    sys.exit(1)
"""
NEW_JUDGE = OLD_JUDGE
ODD_JUDGE = OLD_JUDGE.replace('"bad"', '("bad", "odd")')
WORDING_JUDGE = OLD_JUDGE.replace("refused: ", "REFUSED: ")
# Says "together" when another call of it runs at the same time (each holds a file named by its pid while it runs; waits at most
# 5 s for a second one), "alone" otherwise: the judges of `--jobs N` run concurrently, those of the default one at a time.
TOGETHER_JUDGE = """import os, sys, time
here = os.path.join("running", str(os.getpid()))
os.makedirs("running", exist_ok=True)
open(here, "w").close()
deadline = time.monotonic() + 5
while len(os.listdir("running")) < 2 and time.monotonic() < deadline:
    time.sleep(0.05)
print("together" if len(os.listdir("running")) >= 2 else "alone")
time.sleep(0.5)
os.remove(here)
"""
UPDATER = "import sys\nopen('baseline.tsv', 'w').write(sys.argv[1] + '\\n')\n"


class RunTest(ScratchRepositoryCase):
    def setUp(self) -> None:
        super().setUp()
        self.commit({"old.py": OLD_JUDGE, "new.py": NEW_JUDGE, "odd.py": ODD_JUDGE, "words.py": WORDING_JUDGE,
                     "up.py": UPDATER, "same.tsv": "a\n",
                     "together.py": TOGETHER_JUDGE, "always_together.py": "print('together')\n"}, "first")
        self.commit({"f": "1"}, "fine one")
        self.bad = self.commit({"f": "2"}, "bad two")
        self.odd = self.commit({"f": "3"}, "odd three")
        self.commit({"f": "4"}, "fine four")
        self.fixtures = os.path.join(self.dir, "fixtures.tsv")
        with open(self.fixtures, "w", encoding="utf-8") as f:
            f.write(f"known-bad\t{self.bad}^..{self.bad}\trefused\n")

    def verdicts(self, after: str, *extra: str):
        return self.run_python("-m", "ratchets.parity_run", "verdicts", "--before", "python3 -B old.py {range}",
                               "--after", f"python3 -B {after} {{range}}", "--branch", "main", *extra)

    def test_equal_judges_agree_over_every_landed_range(self) -> None:
        done = self.verdicts("new.py", "--fixtures", self.fixtures)
        self.assertEqual((0, True), (done.returncode, "identical (4 ranges, 1 fixtures)" in done.stdout), done.stdout + done.stderr)

    def test_a_judge_that_refuses_one_more_commit_is_a_difference(self) -> None:
        done = self.verdicts("odd.py")
        self.assertEqual(1, done.returncode, done.stdout)
        self.assertIn("before exit 0, after exit 1", done.stdout)
        self.assertIn(self.odd[:8], done.stdout)

    def test_a_judge_that_words_a_refusal_differently_is_a_difference(self) -> None:
        done = self.verdicts("words.py")
        self.assertEqual(1, done.returncode, done.stdout)
        self.assertIn("+ REFUSED: bad two", done.stdout)

    def keyed(self, *lines: str, expected: bool = True):
        """The candidate prints `lines` (and exits 1) on the `bad` commit; the declared row difference is `effect a.py:f`."""
        self.write("keyed.py", "import subprocess, sys\nhead = sys.argv[1].split('..')[1]\n"
                   "subject = subprocess.run(['git', 'log', '-1', '--format=%s', head], capture_output=True, text=True).stdout\n"
                   f"lines = {list(lines)!r}\n"
                   "if subject.startswith('bad'):\n    print(*lines, sep='\\n')\n    sys.exit(1 if lines else 0)\n")
        self.write("expected-diff.tsv", f"design-baseline.tsv\t+\teffect\ta.py:f\t3\t{WHY}\n")
        judge, table = os.path.join(self.repo, "keyed.py"), os.path.join(self.repo, "expected-diff.tsv")
        before = "python3 -B -c pass {range}"
        return self.run_python("-m", "ratchets.parity_run", "verdicts", "--before", before, "--after", f"python3 -B {judge} {{range}}",
                               "--branch", "main", *(["--expected", table] if expected else []))

    def test_a_difference_only_declared_keys_explain_is_accepted(self) -> None:
        done = self.keyed("  - effect a.py:f new at 3")
        self.assertEqual((0, True), (done.returncode, "1 explained differences" in done.stdout), done.stdout)
        self.assertEqual(1, self.keyed("  - effect a.py:f new at 3", expected=False).returncode)

    def test_a_difference_with_an_undeclared_key_a_keyless_line_or_an_unrelated_gate_is_refused_naming_the_line(self) -> None:
        for lines, named in ((("  - effect a.py:f new at 3", "  - effect b.py:g new at 3"), "effect b.py:g new at 3"),
                             (("  - effect a.py:f new at 3", "THE DESIGN BASELINE GREW"), "THE DESIGN BASELINE GREW"),
                             (("  - effect a.py:f new at 3", "naming: 2 findings"), "naming: 2 findings")):
            done = self.keyed(*lines)
            self.assertEqual(1, done.returncode, done.stdout)
            self.assertRegex(done.stdout, f"UNEXPLAINED \\+ .*{named}.*names no declared key")

    def test_a_gate_flipped_to_refused_by_declared_rows_alone_is_accepted_and_its_frame_alone_is_not(self) -> None:
        done = self.keyed(DESIGN_HEADER, "  - effect a.py:f: 3, past its baseline 2", DESIGN_ADVICE)
        self.assertEqual((0, True), (done.returncode, "1 explained differences" in done.stdout), done.stdout)
        done = self.keyed(DESIGN_HEADER, DESIGN_ADVICE)
        self.assertEqual(1, done.returncode, done.stdout)
        self.assertIn(f"UNEXPLAINED + {DESIGN_HEADER}", done.stdout)

    def test_a_fixture_the_old_judge_holds_cannot_be_compared(self) -> None:
        with open(self.fixtures, "w", encoding="utf-8") as f:
            f.write(f"wrong\t{self.odd}^..{self.odd}\trefused\n")
        done = self.verdicts("new.py", "--fixtures", self.fixtures)
        self.assertEqual(2, done.returncode, done.stdout)
        self.assertIn("wrong", done.stdout)

    def test_a_before_judge_that_could_not_judge_any_range_cannot_be_compared(self) -> None:
        done = self.run_python("-m", "ratchets.parity_run", "verdicts", "--before", "python3 -B -c 'import sys; sys.exit(2)'",
                               "--after", "python3 -B new.py {range}", "--branch", "main")
        self.assertEqual(2, done.returncode, done.stdout)
        self.assertIn("could not judge any range", done.stdout)

    def test_jobs_judge_ranges_concurrently(self) -> None:
        done = self.run_python("-m", "ratchets.parity_run", "verdicts", "--before", "python3 -B together.py {range}",
                               "--after", "python3 -B always_together.py {range}", "--branch", "main", "--jobs", "4")
        self.assertEqual((0, True), (done.returncode, "identical (4 ranges, 0 fixtures)" in done.stdout), done.stdout + done.stderr)

    def test_concurrent_judges_still_name_the_range_that_differs(self) -> None:
        done = self.verdicts("odd.py", "--fixtures", self.fixtures, "--jobs", "3")
        self.assertEqual(1, done.returncode, done.stdout)
        self.assertIn("before exit 0, after exit 1", done.stdout)
        self.assertIn(self.odd[:8], done.stdout)

    def test_judges_get_one_measure_cache_directory_of_the_run_that_the_run_removes(self) -> None:
        shown = os.path.join(self.dir, "cache-seen.txt")
        script = f"import os; open({shown!r}, 'a').write(os.environ.get('RATCHETS_MEASURE_CACHE', 'UNSET') + chr(10))"
        done = self.run_python("-m", "ratchets.parity_run", "verdicts", "--before", f'python3 -B -c "{script}"',
                               "--after", f'python3 -B -c "{script}"', "--branch", "main", "--jobs", "3")
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        with open(shown, encoding="utf-8") as f:
            seen = f.read().split()
        self.assertEqual(8, len(seen), seen)
        self.assertEqual(1, len(set(seen)), seen)
        self.assertNotIn("UNSET", seen)
        self.assertFalse(os.path.exists(seen[0]), "the run's cache directory is removed when it ends")

    def test_too_few_landed_ranges_cannot_be_compared(self) -> None:
        self.assertEqual(2, self.verdicts("new.py", "--min-ranges", "9").returncode)

    def updates(self, before: str, after: str, *files: str):
        flags = [x for f in files for x in ("--file", f)]
        return self.run_python("-m", "ratchets.parity_run", "updates", "--before", before, "--after", after, *flags)

    def test_updates_that_write_the_same_bytes_agree(self) -> None:
        done = self.updates("python3 -B up.py x", "python3 -B up.py x", "baseline.tsv")
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)

    def test_updates_that_write_other_bytes_differ(self) -> None:
        done = self.updates("python3 -B up.py x", "python3 -B up.py y", "baseline.tsv")
        self.assertEqual(1, done.returncode, done.stdout)
        self.assertIn("different bytes", done.stdout)

    def test_an_update_that_writes_nothing_where_the_other_does_differs(self) -> None:
        done = self.updates("python3 -B up.py x", "python3 -B -c pass", "baseline.tsv")
        self.assertEqual(1, done.returncode, done.stdout)

    def test_updates_that_write_the_same_bytes_but_exit_differently_differ(self) -> None:
        done = self.updates("python3 -B up.py x", "python3 -B -c \"import sys; open('baseline.tsv', 'w').write('x\\n'); sys.exit(3)\"",
                            "baseline.tsv")
        self.assertEqual(1, done.returncode, done.stdout + done.stderr)
        self.assertIn("exited 0 (consumer) and 3 (library)", done.stdout)

    def declared_updates(self, after: str, expected: bool = True):
        """The consumer's update writes OLD_BASELINE and exits 0; the library's runs `after`. Declared: `effect a.py:f`."""
        self.write("expected-diff.tsv", f"design-baseline.tsv\t+\teffect\ta.py:f\t3\t{WHY}\n")
        self.write("old_up.py", f"open('b.tsv', 'wb').write({OLD_BASELINE!r})\nprint({WROTE!r})\n")
        self.write("new_up.py", after)
        table = os.path.join(self.repo, "expected-diff.tsv")
        done = self.run_python("-m", "ratchets.parity_run", "updates", "--before", "python3 -B old_up.py",
                               "--after", "python3 -B new_up.py", "--file", "b.tsv", *(["--expected", table] if expected else []))
        return done

    def test_updates_differing_only_by_declared_rows_pass_with_expected_and_fail_without(self) -> None:
        rises = (f"import sys\nopen('b.tsv', 'wb').write({DECLARED_BASELINE!r})\nprint({WROTE!r})\n"
                 f"print({RISES!r}, '  - effect a.py:f new at 3', sep='\\n', file=sys.stderr)\nsys.exit(1)\n")
        done = self.declared_updates(rises)
        self.assertEqual((0, True), (done.returncode, "2 explained differences" in done.stdout), done.stdout + done.stderr)
        done = self.declared_updates(rises, expected=False)
        self.assertEqual(1, done.returncode, done.stdout)
        self.assertEqual("parity updates: the update exited 0 (consumer) and 1 (library)\nb.tsv: the two updates wrote different bytes",
                         done.stdout.strip())

    def test_updates_with_an_undeclared_row_an_unexplained_exit_or_an_undeclared_refusal_fail_naming_it(self) -> None:
        cases = ((f"open('b.tsv', 'wb').write({DECLARED_BASELINE.replace(b'c.py:h', b'd.py:h')!r})\nprint({WROTE!r})\n",
                  "UNEXPLAINED b.tsv: + effect\td.py:h\t2  (no declared row)"),
                 (f"import sys\nopen('b.tsv', 'wb').write({OLD_BASELINE!r})\nprint({WROTE!r})\nsys.exit(1)\n",
                  "UNEXPLAINED exit 0 -> 1 with no differing line"),
                 (f"import sys\nprint({REFUSING!r}, '  - effect b.py:g new at 3', sep='\\n', file=sys.stderr)\nsys.exit(1)\n",
                  "UNEXPLAINED +   - effect b.py:g new at 3  (names no declared key)"),
                 (f"open('b.tsv', 'wb').write({OLD_BASELINE.replace(b'# design', b'# Design')!r})\nprint({WROTE!r})\n",
                  "UNEXPLAINED b.tsv: + # Design baseline  (no declared row)"))
        for script, named in cases:
            done = self.declared_updates(script)
            self.assertEqual(1, done.returncode, done.stdout + done.stderr)
            self.assertIn(named, done.stdout)

    def test_updates_with_a_declared_refusal_pass(self) -> None:
        refusal = f"import sys\nprint({REFUSING!r}, '  - effect a.py:f new at 3', sep='\\n', file=sys.stderr)\nsys.exit(1)\n"
        self.write("b.tsv", OLD_BASELINE.decode())
        done = self.declared_updates(refusal)
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)

    def rows(self, before: str, after: str, *extra: str):
        for name, text in (("before/a.tsv", before), ("after/a.tsv", after)):
            os.makedirs(os.path.join(self.dir, os.path.dirname(name)), exist_ok=True)
            with open(os.path.join(self.dir, name), "w", encoding="utf-8") as f:
                f.write(text)
        return self.run_python("-m", "ratchets.parity_run", "rows", "--before", os.path.join(self.dir, "before"),
                               "--after", os.path.join(self.dir, "after"), *extra)

    def test_rows_that_match_pass_and_a_changed_row_fails(self) -> None:
        self.assertEqual(0, self.rows("x\ny\n", "y\nx\n").returncode)
        done = self.rows("x\ny\n", "x\nz\n")
        self.assertEqual(1, done.returncode)
        self.assertIn("- a.tsv: y", done.stdout)

    def test_an_expected_difference_passes_and_a_stale_one_fails(self) -> None:
        table = os.path.join(self.dir, "expected-diff.tsv")
        with open(table, "w", encoding="utf-8") as f:
            f.write(f"a.tsv\t+\tz\t{WHY}\na.tsv\t-\ty\t{WHY}\n")
        self.assertEqual(0, self.rows("x\ny\n", "x\nz\n", "--expected", table).returncode)
        done = self.rows("x\ny\n", "x\ny\n", "--expected", table)
        self.assertEqual(1, done.returncode)
        self.assertIn("no longer occurs", done.stdout)

    def test_an_empty_side_cannot_be_compared(self) -> None:
        os.makedirs(os.path.join(self.dir, "empty"))
        done = self.run_python("-m", "ratchets.parity_run", "rows", "--before", os.path.join(self.dir, "empty"),
                               "--after", os.path.join(self.dir, "empty"))
        self.assertEqual(2, done.returncode)


if __name__ == "__main__":
    unittest.main()
