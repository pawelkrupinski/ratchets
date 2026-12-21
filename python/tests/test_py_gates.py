"""The Python quality and design gates over a scratch repository: the measures (cognitive, cyclomatic, lines, clones,
cycles), and each gate held red by a planted violation, green again when it is cut back, and exit 2 -- never a pass -- when
the measure read nothing."""
from __future__ import annotations

import ast
import contextlib
import io
import os
import tempfile
import unittest
from typing import List, Tuple

from ratchets import config
from ratchets import design_check
from ratchets import py_functions
from ratchets import py_measure
from ratchets import py_quality
from ratchets import py_sources
from ratchets import tool_git
from ratchets.seams.tool_files import Files
from scratch_git import commit_all, scratch_repo

REGISTRY = "\n".join([
    "setting\tpython-roots\tpkg",
    "setting\tdesign-rules\tdesign-rules.tsv",
    "setting\tdesign-exemptions\tquality/design-exemptions.tsv",
    "setting\tquality-baseline\tquality/py-quality-baseline.tsv",
    "setting\tdesign-baseline\tquality/design-baseline.tsv",
    "setting\tquality-exceptions\tquality/quality-exceptions.tsv",
    "table\tquality/design-exemptions.tsv\ttrailers=Design:mixed",
    "floor\tquality/py-quality-baseline.tsv:python-files\t1",
    "floor\tquality/design-baseline.tsv:python-files\t1",
    "",
])
BRANCHY = "def branchy(x):\n" + "".join(f"    if x == {i}:\n        return {i}\n" for i in range(12)) + "    return -1\n"


def body_of(name: str, size: int) -> str:
    return f"def {name}(a, b):\n" + "".join(f"    total_{i} = a * {i} + b - {i}\n" for i in range(size)) + "    return a\n"


class MeasureTest(unittest.TestCase):
    def test_function_measures_count_decisions_and_nesting(self) -> None:
        source = "def f(x):\n    if x:\n        for i in x:\n            if i and x:\n                return i\n    return 0\n"
        [fn] = py_functions.functions(ast.parse(source))
        self.assertEqual((fn.cognitive, fn.cyclomatic, fn.lines), (7, 5, 6))

    def test_repeated_names_are_numbered_in_file_order(self) -> None:
        self.assertEqual(py_measure.numbered_keys("a.py", ["f", "g", "f"]), ["a.py:f", "a.py:g", "a.py:f#2"])

    def test_rows_hold_a_long_function_a_copy_and_a_cycle(self) -> None:
        sources = {"a.py": body_of("one", 30) + "import b\n", "b.py": body_of("two", 30).replace("two", "one") + "import a\n"}
        rows, unparsed = py_measure.measure(sources, "")
        kinds = {(k, key) for k, key, _ in rows}
        self.assertEqual(unparsed, [])
        self.assertIn(("copies", "a.py|b.py"), kinds)
        self.assertIn(("cycle", "a.py|b.py"), kinds)
        self.assertIn(("method-lines", "a.py:one"), kinds)

    def test_a_file_that_does_not_parse_is_no_measurement(self) -> None:
        rows, unparsed = py_measure.measure({"bad.py": "def (:\n", "ok.py": "x = 1\n"}, "")
        self.assertNotIn("bad.py", {key.split(":")[0] for kind, key, _ in rows if kind == "cyclomatic"})
        self.assertEqual(len(unparsed), 1)
        with self.assertRaises(ValueError):
            py_measure.refuse_unparsed(unparsed)


class GateTest(unittest.TestCase):
    def setUp(self) -> None:
        self.old_cwd = os.getcwd()
        self.tmp = tempfile.TemporaryDirectory()
        self.root = scratch_repo(os.path.join(self.tmp.name, "repo"))
        self.write("ratchets.tsv", REGISTRY)
        self.write("design-rules.tsv", "")
        self.write("quality/design-exemptions.tsv", "")
        self.write("quality/quality-exceptions.tsv", "")
        self.write("pkg/ok.py", "def fine(x):\n    return x\n")
        commit_all(self.root, "start")

    def tearDown(self) -> None:
        os.chdir(self.old_cwd)
        self.tmp.cleanup()

    def write(self, relative: str, text: str) -> None:
        path = os.path.join(self.root, relative)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)

    def gate(self, module, command: str) -> Tuple[int, str]:
        err = io.StringIO()
        out = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(out):
            code = module.main([command, "--root", self.root])
        return code, out.getvalue() + err.getvalue()

    def test_a_planted_branchy_function_turns_the_quality_gate_red_and_cutting_it_back_green(self) -> None:
        self.assertEqual(self.gate(py_quality, "update")[0], 0)
        self.assertEqual(self.gate(py_quality, "check")[0], 0)
        self.write("pkg/branchy.py", BRANCHY)
        commit_all(self.root, "plant")
        code, said = self.gate(py_quality, "check")
        self.assertEqual(code, 1)
        self.assertIn("branchy", said)
        self.write("pkg/branchy.py", "def branchy(x):\n    return x\n")
        commit_all(self.root, "cut back")
        self.assertEqual(self.gate(py_quality, "check")[0], 0)

    def test_a_planted_state_turns_the_design_gate_red(self) -> None:
        self.assertEqual(self.gate(design_check, "update")[0], 0)
        self.write("pkg/state.py", "CACHE = {}\n\n\ndef put(k, v):\n    CACHE[k] = v\n")
        commit_all(self.root, "plant")
        code, said = self.gate(design_check, "check")
        self.assertEqual(code, 1)
        self.assertIn("state", said)

    def test_a_gate_that_read_no_python_could_not_measure(self) -> None:
        self.write("ratchets.tsv", REGISTRY.replace("python-roots\tpkg", "python-roots\tnowhere"))
        commit_all(self.root, "wrong place")
        for module in (py_quality, design_check):
            code, said = self.gate(module, "check")
            self.assertEqual(code, 2, said)

    def test_an_unparseable_file_makes_both_gates_exit_2(self) -> None:
        self.write("pkg/bad.py", "def (:\n")
        commit_all(self.root, "broken")
        for module in (py_quality, design_check):
            self.assertEqual(self.gate(module, "check")[0], 2)

    def test_no_python_roots_setting_is_an_error(self) -> None:
        self.write("ratchets.tsv", REGISTRY.replace("setting\tpython-roots\tpkg\n", ""))
        self.assertEqual(self.gate(py_quality, "check")[0], 2)


class OptInSettingsTest(unittest.TestCase):
    """`python-extra-rows` (a consumer's family rows) and `python-strict-files`: opt-in, and the gate is unchanged without them."""

    def setUp(self) -> None:
        self.old_cwd = os.getcwd()
        self.tmp = tempfile.TemporaryDirectory()
        self.root = scratch_repo(os.path.join(self.tmp.name, "repo"))
        self.registry("")
        self.write("design-rules.tsv", "")
        self.write("quality/design-exemptions.tsv", "")
        self.write("quality/quality-exceptions.tsv", "")
        self.write("pkg/ok.py", "def fine(x):\n    return x\n")
        self.write("pkg/strict.py", "def fine(x):\n    return x\n")
        commit_all(self.root, "start")

    def tearDown(self) -> None:
        os.chdir(self.old_cwd)
        self.tmp.cleanup()

    def registry(self, extra: str) -> None:
        self.write("ratchets.tsv", REGISTRY + extra)

    def write(self, relative: str, text: str) -> None:
        path = os.path.join(self.root, relative)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)

    def baseline(self) -> str:
        with open(os.path.join(self.root, "quality/py-quality-baseline.tsv"), encoding="utf-8") as handle:
            return handle.read()

    def gate(self, command: str) -> Tuple[int, str]:
        err, out = io.StringIO(), io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(out):
            code = py_quality.main([command, "--root", self.root])
        return code, out.getvalue() + err.getvalue()

    def families(self, score: str) -> str:
        return "setting\tpython-extra-rows\tprintf 'limit\\tfamily\\t20\\nfamily\\tpkg/ok.py:Root\\t" + score + "\\n'\n"

    def test_without_the_settings_no_family_is_frozen_and_the_header_says_nothing_of_one(self) -> None:
        self.assertEqual(0, self.gate("update")[0])
        self.assertNotIn("family", self.baseline())

    def test_extra_rows_freeze_every_family_and_a_rise_of_one_is_refused_whatever_a_trailer_says(self) -> None:
        self.registry(self.families("3"))
        self.assertEqual(0, self.gate("update")[0])
        self.assertIn("family\tpkg/ok.py:Root\t3\n", self.baseline())
        self.assertIn("limit\tfamily\t20\n", self.baseline())
        self.assertEqual(0, self.gate("check")[0])
        self.registry(self.families("4"))
        code, said = self.gate("check")
        self.assertEqual(1, code, said)
        self.assertIn("pkg/ok.py:Root", said)

    def test_a_new_family_within_the_limit_is_admitted_but_recorded_by_update_before_a_check_passes(self) -> None:
        self.registry("setting\tpython-extra-rows\ttrue\n")
        self.assertEqual(0, self.gate("update")[0])
        self.registry(self.families("3"))
        code, said = self.gate("check")
        self.assertEqual(1, code, said)
        self.assertIn("new at 3", said)
        self.assertEqual(0, self.gate("update")[0])
        self.assertEqual(0, self.gate("check")[0])

    def test_an_extra_rows_command_that_fails_is_could_not_measure(self) -> None:
        self.registry("setting\tpython-extra-rows\tfalse\n")
        code, said = self.gate("check")
        self.assertEqual(2, code, said)
        self.assertIn("python-extra-rows", said)

    def test_a_strict_file_may_have_no_row_past_a_limit_even_when_the_baseline_holds_one(self) -> None:
        self.write("pkg/strict.py", BRANCHY)
        self.write("pkg/other.py", BRANCHY.replace("branchy", "other"))
        commit_all(self.root, "branchy")
        self.assertEqual(0, self.gate("update")[0])
        self.assertIn("pkg/strict.py:branchy", self.baseline())
        self.assertEqual(0, self.gate("check")[0])
        self.registry("setting\tpython-strict-files\techo pkg/strict.py\n")
        code, said = self.gate("check")
        self.assertEqual(1, code, said)
        self.assertIn("pkg/strict.py:branchy", said)
        self.assertNotIn("pkg/other.py:other", said)

    def test_a_strict_files_command_that_fails_is_could_not_measure(self) -> None:
        self.registry("setting\tpython-strict-files\tfalse\n")
        self.assertEqual(2, self.gate("check")[0])

    def test_every_python_file_includes_the_self_tests_the_held_ones_leave_out(self) -> None:
        self.write("pkg/ok_test.py", "def test_fine():\n    pass\n")
        commit_all(self.root, "a self-test")
        git = tool_git.Git.here(self.root)
        registry = config.load(Files.here(), self.root, {})
        self.assertNotIn("pkg/ok_test.py", py_sources.read(git, registry))
        self.assertIn("pkg/ok_test.py", py_sources.read_all(git, registry))
        self.assertEqual(sorted(list(py_sources.read(git, registry)) + ["pkg/ok_test.py"]), sorted(py_sources.read_all(git, registry)))

    def test_the_report_lists_the_worst_rows_past_each_limit_and_judges_nothing(self) -> None:
        self.write("pkg/branchy.py", BRANCHY)
        commit_all(self.root, "branchy")
        code, said = self.gate("report")
        self.assertEqual(0, code, said)
        self.assertIn("## cognitive (limit 10)", said)
        self.assertIn("- `pkg/branchy.py:branchy`", said)
        self.assertIn("- none past it", said)


class UnadmittedSettingTest(unittest.TestCase):
    """`quality-unadmitted` / `design-unadmitted`: the kinds no trailer admits a rise of. The default is what the gates always
    refused (every quality kind; the design gate's Naming and Design kinds); `none` hands them to their trailers."""

    def setUp(self) -> None:
        self.old_cwd = os.getcwd()  # a gate run with --root enters the checkout
        self.addCleanup(os.chdir, self.old_cwd)

    def specs(self, rows: str) -> Tuple[object, object]:
        registry = config.parse(rows)
        return py_quality.spec_for(registry), design_check.spec_for(registry)

    def test_the_default_is_every_quality_kind_and_the_naming_and_design_kinds(self) -> None:
        quality, design = self.specs("")
        self.assertEqual(py_quality.KINDS, quality.unadmitted)
        self.assertEqual(design_check.TRAILERS["Naming"] + design_check.TRAILERS["Design"], design.unadmitted)
        self.assertEqual({"Coupling": design_check.TRAILERS["Coupling"]}, {t: k for t, k in design.admitted.items() if k})

    def test_none_admits_every_kind_by_its_trailer(self) -> None:
        quality, design = self.specs("setting\tquality-unadmitted\tnone\nsetting\tdesign-unadmitted\tnone\n")
        self.assertEqual((), quality.unadmitted)
        self.assertEqual((), design.unadmitted)
        self.assertEqual(py_quality.TRAILERS, quality.admitted)
        self.assertEqual(design_check.TRAILERS, design.admitted)

    def test_a_named_subset_stays_unadmitted(self) -> None:
        quality, design = self.specs("setting\tquality-unadmitted\tcopies cycle\nsetting\tdesign-unadmitted\teffect\n")
        self.assertEqual(("copies", "cycle"), quality.unadmitted)
        self.assertEqual(("effect",), design.unadmitted)
        self.assertEqual(("cognitive", "cyclomatic", "inner-defs"), quality.admitted["Complexity"])

    def test_the_header_states_what_the_settings_say(self) -> None:
        default_quality, default_design = self.specs("")
        none_quality, none_design = self.specs("setting\tquality-unadmitted\tnone\nsetting\tdesign-unadmitted\tnone\n")
        some_quality, _ = self.specs("setting\tquality-unadmitted\tcopies cycle\n")
        self.assertIn("NO trailer adds or raises a row, nor a limit", default_quality.header)
        self.assertIn("NO trailer raises suffix, abbreviation", default_design.header)
        self.assertIn("rises only in a commit carrying its kind's trailer", none_quality.header)
        self.assertNotIn("NO trailer", none_design.header)
        self.assertNotIn("no trailer adds a baseline row", none_design.hint)
        self.assertIn("NO trailer raises copies, cycle; the other kinds rise only", some_quality.header)

    def test_an_unknown_kind_or_an_empty_list_is_refused(self) -> None:
        for row in ("quality-unadmitted\tcognitve", "quality-unadmitted\tnone cycle", "design-unadmitted\tnope", "design-unadmitted\t"):
            with self.assertRaises(ValueError, msg=row):
                self.specs("setting\t" + row + "\n")

    def test_a_gate_with_an_unknown_kind_could_not_measure(self) -> None:
        with tempfile.TemporaryDirectory() as work:
            root = scratch_repo(os.path.join(work, "repo"))
            for name, text in (("ratchets.tsv", REGISTRY + "setting\tquality-unadmitted\tbogus\n"), ("design-rules.tsv", ""),
                               ("quality/design-exemptions.tsv", ""), ("quality/quality-exceptions.tsv", ""),
                               ("pkg/ok.py", "def fine(x):\n    return x\n")):
                os.makedirs(os.path.dirname(os.path.join(root, name)), exist_ok=True)
                with open(os.path.join(root, name), "w", encoding="utf-8") as handle:
                    handle.write(text)
            commit_all(root, "start")
            with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(2, py_quality.main(["check", "--root", root]))


if __name__ == "__main__":
    unittest.main()
