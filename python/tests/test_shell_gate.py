"""THE SHELL GATE (shell_gate.py over the measure and the baseline engine), run as a tool over a scratch repository: which files are
read, what is frozen, held, refused and recorded, and the measures that are no verdict. Moved from core's test_shell_gate.py (the
measure's own specs are test_shell_measure.py)."""
from __future__ import annotations

import os
import unittest
from typing import Dict, Optional, Tuple

from scratch_git import ScratchRepositoryCase

LONG = "#!/bin/bash\n" + ":\n" * 151
BUSY = "#!/bin/bash\n" + "".join(f"if a{i}; then :; fi\n" for i in range(11))
BASELINE = "quality/shell-baseline.tsv"
FLOOR = f"floor\t{BASELINE}:shell-scripts\t2\n"
EXCEPTIONS = "quality/shell-exceptions.tsv"
WHY = "bootstrap: assembles the release image from vendor scripts, one step after another with no logic to move out"


class ShellGate(ScratchRepositoryCase):
    registry = FLOOR

    def tool(self, files: Dict[str, Optional[str]], message: str = "files") -> str:
        return self.commit({"ratchets.tsv": self.registry, **files}, message)

    def gate(self, command: str, *argv: str) -> Tuple[int, str]:
        done = self.run_python("-m", "ratchets.shell_gate", command, *argv)
        return done.returncode, done.stdout + done.stderr

    def baseline(self) -> str:
        with open(os.path.join(self.repo, BASELINE), encoding="utf-8") as handle:
            return handle.read()

    def frozen(self, files: Dict[str, Optional[str]]) -> None:
        """`files` committed with a baseline recorded over them."""
        self.tool(files)
        code, out = self.gate("update")
        self.assertEqual(0, code, out)
        self.commit({BASELINE: self.baseline()}, "baseline")


class Verdicts(ShellGate):
    def test_a_script_past_a_limit_is_frozen_then_held_then_refused_when_it_grows(self) -> None:
        self.frozen({"a.sh": LONG, "b.sh": ":\n", "c": BUSY})
        self.assertIn("shell-lines\ta.sh\t151\n", self.baseline())
        self.assertIn("shell-decisions\tc:<top>\t11\n", self.baseline())  # an extension-less file with a shell shebang
        self.assertEqual(0, self.gate("check")[0])
        self.commit({"a.sh": LONG + ":\n"}, "grow")
        code, out = self.gate("check")
        self.assertEqual(1, code, out)
        self.assertIn("shell-lines a.sh: 152, past its baseline 151", out)

    def test_a_new_busy_script_is_refused_with_no_row_to_hide_in(self) -> None:
        self.frozen({"a.sh": ":\n", "b.sh": ":\n"})
        self.commit({"new": BUSY}, "busy")
        code, out = self.gate("check")
        self.assertEqual(1, code, out)
        self.assertIn("shell-decisions new:<top>: 11, past the limit 10 (no baseline row)", out)

    def test_a_fall_is_refused_until_update_records_it(self) -> None:
        self.frozen({"a.sh": LONG, "b.sh": ":\n"})
        self.commit({"a.sh": LONG[:-2]}, "shorter")
        code, out = self.gate("check")
        self.assertEqual(1, code, out)
        self.assertIn("UNRECORDED", out)
        self.assertEqual(0, self.gate("update")[0])
        self.assertNotIn("shell-lines\ta.sh", self.baseline())  # at the limit: no row left

    def test_update_records_no_rise(self) -> None:
        self.frozen({"a.sh": LONG, "b.sh": ":\n"})
        self.commit({"a.sh": LONG + ":\n"}, "grow")
        code, out = self.gate("update")
        self.assertNotEqual(0, code, out)
        self.assertIn("refusing to record a rise", out)
        self.assertIn("shell-lines\ta.sh\t151\n", self.baseline())

    def test_a_baseline_grown_in_a_range_is_refused_whatever_trailer_the_commit_carries(self) -> None:
        self.frozen({"a.sh": LONG, "b.sh": ":\n"})
        before = self.commit({"README": "y"}, "before")
        head = self.commit({"a.sh": LONG + ":\n", BASELINE: self.baseline().replace("a.sh\t151", "a.sh\t152")}, "grow\n\nDesign: the installer grew")
        code, out = self.gate("check", "--range", f"{before}..{head}")
        self.assertEqual(1, code, out)
        self.assertIn("GREW", out)

    def test_self_tests_fixtures_and_other_languages_are_left_out(self) -> None:
        self.tool({"a.sh": ":\n", "b.sh": ":\n", "x-test.sh": LONG, "x-mutation-test.sh": LONG, "test-x": BUSY, "fixtures/f.sh": LONG,
                   "p.py": "#!/usr/bin/env python3\n" + "x = 1\n" * 200, "tool": "#!/usr/bin/env python3\n" + "x = 1\n" * 200})
        self.assertEqual(0, self.gate("update")[0])
        self.assertEqual(0, self.baseline().count("\nshell-"))

    def test_a_shebang_decides_for_an_extensionless_file_and_dash_zsh_and_bash_are_shell(self) -> None:
        self.tool({"run": "#!/usr/bin/env bash\n" + ":\n" * 151, "zsh-tool": "#!/bin/zsh\n" + ":\n" * 151, "a.bash": ":\n"})
        self.assertEqual(0, self.gate("update")[0])
        self.assertIn("shell-lines\trun\t151\n", self.baseline())
        self.assertIn("shell-lines\tzsh-tool\t151\n", self.baseline())

    def test_only_the_roots_are_measured(self) -> None:
        self.registry = FLOOR + "setting\tshell-roots\tbin\n"
        self.tool({"bin/a.sh": ":\n", "bin/b.sh": ":\n", "other/c.sh": LONG})
        self.assertEqual(0, self.gate("update")[0])
        self.assertNotIn("other/c.sh", self.baseline())


class Rows(ShellGate):
    def test_rows_lists_every_measured_row_within_its_limit_or_not_and_judges_nothing(self) -> None:
        self.tool({"a.sh": LONG, "b.sh": ":\n"})
        code, out = self.gate("rows")
        self.assertEqual(0, code, out)
        self.assertIn("shell-lines\ta.sh\t151\n", out)
        self.assertIn("shell-lines\tb.sh\t1\n", out)  # within its limit: listed all the same

    def test_rows_of_a_tree_with_no_shell_is_could_not_measure(self) -> None:
        self.tool({"a.py": "x = 1\n"})
        self.assertEqual(2, self.gate("rows")[0])


class Limits(ShellGate):
    def test_the_registry_sets_the_limits_and_the_baseline_records_them(self) -> None:
        self.registry = FLOOR + "setting\tshell-limits\tshell-lines=5 shell-decisions=10 shell-function-lines=50 shell-nesting=4\n"
        self.tool({"a.sh": ":\n" * 6, "b.sh": ":\n"})
        self.assertEqual(0, self.gate("update")[0])
        self.assertIn("limit\tshell-lines\t5\n", self.baseline())
        self.assertIn("shell-lines\ta.sh\t6\n", self.baseline())

    def test_a_limit_that_is_no_kind_equals_n_or_that_is_missing_is_could_not_measure(self) -> None:
        for bad in ("shell-lines=5", "shell-lines=x shell-decisions=1 shell-function-lines=1 shell-nesting=1", "bogus=1"):
            self.registry = FLOOR + f"setting\tshell-limits\t{bad}\n"
            self.tool({"a.sh": ":\n", "b.sh": ":\n"})
            code, out = self.gate("update")
            self.assertEqual(2, code, f"{bad}: {out}")


class NoVerdict(ShellGate):
    def test_a_scan_below_the_floor_is_could_not_measure_for_check_and_update(self) -> None:
        limits = "limit\tshell-lines\t150\nlimit\tshell-decisions\t10\nlimit\tshell-function-lines\t50\nlimit\tshell-nesting\t4\n"
        self.tool({"a.sh": LONG, BASELINE: limits})
        for command in ("update", "check"):
            code, out = self.gate(command)
            self.assertEqual(2, code, out)
            self.assertIn("expected at least 2", out)

    def test_a_tree_with_no_shell_is_could_not_measure_even_with_no_floor(self) -> None:
        self.registry = ""
        self.tool({"a.py": "x = 1\n", "b.py": "x = 1\n"})
        code, out = self.gate("update")
        self.assertEqual(2, code, out)
        self.assertIn("finds none", out)

    def test_check_with_no_baseline_is_could_not_measure_not_a_violation(self) -> None:
        self.tool({"a.sh": ":\n", "b.sh": ":\n"})
        code, out = self.gate("check")
        self.assertEqual(2, code, out)
        self.assertIn("freeze today's rows", out)

    def test_no_root_is_could_not_measure(self) -> None:
        self.registry = FLOOR + "setting\tshell-roots\t \n"
        self.tool({"a.sh": ":\n", "b.sh": ":\n"})
        code, out = self.gate("update")
        self.assertEqual(2, code, out)
        self.assertIn("shell-roots", out)


class Exceptions(ShellGate):
    registry = FLOOR + f"setting\tshell-exceptions\t{EXCEPTIONS}\ntable\t{EXCEPTIONS}\ttrailers=Design:shell-lines,shell-decisions,shell-function-lines,shell-nesting;limited=yes\n"

    def test_a_dated_row_keeps_a_script_out_of_the_baseline_and_holds_it_to_its_limit(self) -> None:
        row = f"shell-lines\ta.sh\t2026-12-21\t{WHY}\t151\n"
        self.tool({"a.sh": LONG, "b.sh": ":\n", EXCEPTIONS: row})
        self.assertEqual(0, self.gate("update")[0])
        self.assertNotIn("a.sh", self.baseline())
        self.commit({BASELINE: self.baseline()}, "baseline")
        self.assertEqual(0, self.gate("check")[0])
        self.commit({"a.sh": LONG + ":\n"}, "grow")
        code, out = self.gate("check")
        self.assertEqual(1, code, out)
        self.assertIn("shell-lines a.sh", out)

    def test_rows_out_lists_every_row_past_a_limit_the_excepted_ones_too(self) -> None:
        row = f"shell-lines\ta.sh\t2026-12-21\t{WHY}\t151\n"
        self.tool({"a.sh": LONG, "b.sh": ":\n", "c": BUSY, EXCEPTIONS: row})
        self.assertEqual(0, self.gate("update", "--rows-out", "rows.tsv")[0])
        with open(os.path.join(self.repo, "rows.tsv"), encoding="utf-8") as handle:
            self.assertEqual(["shell-decisions\tc:<top>\t11", "shell-lines\ta.sh\t151"], sorted(handle.read().splitlines()))

    def test_rows_out_of_a_clean_tree_is_a_comment_not_an_empty_file(self) -> None:
        self.tool({"a.sh": ":\n", "b.sh": ":\n"})
        self.assertEqual(0, self.gate("update", "--rows-out", "rows.tsv")[0])
        with open(os.path.join(self.repo, "rows.tsv"), encoding="utf-8") as handle:
            self.assertEqual("# shell gate: no row past a limit\n", handle.read())


if __name__ == "__main__":
    unittest.main()
