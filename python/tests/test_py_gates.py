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
from ratchets import tool_git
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


if __name__ == "__main__":
    unittest.main()
