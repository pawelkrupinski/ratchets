#!/usr/bin/env python3
"""THE `mixed` RULE'S CHOICES (model.Choice; the owner, 2026-12-22): a shape that must not count and its twin that must, for each
reading, in every language that has the shape --

  1  a value choice (`a if c else b`, `c ? a : b`, `and` / `or`) none of whose operands reaches an effect is no decision; one with
     an effect-call operand (`x is None or not probe(x)`) still is
  2  (Python and JS only) a `for` whose body is ONE call on the loop variable is no decision, over a value reaching no effect; a
     guard in its body, a second statement, or a value read from IO keeps it one
  3  `map` / `filter` / `next(filter(...))` / `any` / `all`, and JS `.map` / `.filter` / `.find` / `.some` / `.every` /
     `.forEach`, count the loop and condition they stand for when their function reaches an effect; over a pure function, none.
     Python's lazy spellings (`next(filter(None, map(read, xs)), None)`, `any(map(functools.partial(io, a), xs))`,
     `any(itertools.starmap(...))`, `filter(pred, read(p))`) score as the `for ... if` they replace
  4  a module-level `functools` cache on a function reaching an effect (its own body's, a same-file helper's or a measured file's it calls through an import) is module `state`;
     one on a pure function is not

Each pair is proved red by test_design_mutation.py (the rules, and the Python, Swift and Kotlin readings) and test_js_facts.py's
choice mutants (the JS reading; its JS pairs are there, beside the extractor's other node runs): take a reading out and its pair fails.
"""
from __future__ import annotations

import unittest
from typing import Dict, Tuple

from ratchets import design_lint
from ratchets.mobile_choices import HIGHER_ORDER_METHODS
from test_design_rules import EXTRA, kinds, py
from test_mobile_facts import RULES as MOBILE_RULES
from test_mobile_facts import kotlin, swift

PYTHON = """import functools
import itertools
import subprocess
from functools import partial


def probe(x):
    return subprocess.run(x)


def pure_value_choice(argv, d):
    if d is None or not d.ok:
        return subprocess.run(argv if argv else ["x"])


def io_value_choice(argv, d):
    if d is None or not probe(d):
        return subprocess.run(argv)


def pure_ternary(argv):
    mode = "a" if argv else "b"
    flag = argv and argv[0]
    return subprocess.run([mode, flag])


def io_ternary(argv):
    mode = "a" if probe(argv) else "b"
    flag = argv and probe(argv[0])
    return subprocess.run([mode, flag])


def single_call_loops(paths, flag):
    if flag:
        return None
    for p in sorted(paths):
        subprocess.run(p)
    for q in paths:
        q.kill()


def guarded_loop(paths, flag):
    if flag:
        return None
    for p in paths:
        if p:
            subprocess.run(p)


def two_call_loop(paths, flag):
    if flag:
        return None
    for p in paths:
        subprocess.run(p)
        subprocess.run(p)


def other_call_loop(paths, flag):
    if flag:
        return None
    for p in paths:
        subprocess.run(flag)


def loop_over_io(paths, flag):
    if flag:
        return None
    for p in probe(paths):
        subprocess.run(p)


def loop_form(paths, flag):
    if flag:
        return None
    for p in paths:
        subprocess.run(p)


def comprehension_form(paths, flag):
    if flag:
        return None
    [subprocess.run(p) for p in paths]


def set_form(paths, flag):
    if flag:
        return None
    {subprocess.run(p) for p in paths}


def dict_form(paths, flag):
    if flag:
        return None
    {p: subprocess.run(p) for p in paths}


def generator_form(paths, flag):
    if flag:
        return None
    list(subprocess.run(p) for p in paths)


def map_form(paths, flag):
    if flag:
        return None
    list(map(subprocess.run, paths))


def loop_form_over_io(paths, flag):
    if flag:
        return None
    for p in probe(paths):
        subprocess.run(p)


def comprehension_form_over_io(paths, flag):
    if flag:
        return None
    [subprocess.run(p) for p in probe(paths)]


def map_form_over_io(paths, flag):
    if flag:
        return None
    list(map(subprocess.run, probe(paths)))


def comprehension_with_if(paths, flag):
    if flag:
        return None
    [subprocess.run(p) for p in paths if p]


def nested_generators(paths, flag):
    if flag:
        return None
    [subprocess.run(q) for q in paths for p in q]


def filtered_map(paths, flag):
    if flag:
        return None
    list(map(lambda p: subprocess.run(p), filter(probe, paths)))


def early_stop_any(paths, flag):
    if flag:
        return None
    any(subprocess.run(p) for p in paths)


def early_stop_next(paths, flag):
    if flag:
        return None
    next(subprocess.run(p) for p in paths)


def pure_higher_order(argv):
    names = list(map(str.upper, argv))
    found = next(filter(str.isdigit, filter(None, argv)), None)
    ok = any(a.endswith("x") for a in argv)
    each = list(map(probe, argv))
    return subprocess.run([*names, found, ok, each])


def io_filter(argv):
    binary = next(filter(probe, filter(None, [argv])), None)
    return subprocess.run(binary)


def io_any(argv):
    if any(probe(a) for a in argv):
        return subprocess.run(argv)


def io_map(argv):
    found = list(map(lambda a: probe(a) or a, argv))
    return subprocess.run(found)


def run_pair(a, x):
    return subprocess.run([a, x])


def first_answer_loop(xs):
    for x in xs:
        answer = probe(x)
        if answer:
            return answer
    return None


def first_answer_lazy(xs):
    return next(filter(None, map(probe, xs)), None)


def any_answer_loop(a, xs):
    for x in xs:
        if run_pair(a, x):
            return True
    return False


def any_answer_partial(a, xs):
    return any(map(functools.partial(run_pair, a), xs))


def any_answer_imported_partial(a, xs):
    return any(map(partial(run_pair, a), xs))


def any_pair_loop(pairs):
    for a, x in pairs:
        if run_pair(a, x):
            return True
    return False


def any_pair_starmap(pairs):
    return any(itertools.starmap(functools.partial(run_pair), pairs))


def digits_of_io_loop(path):
    found = []
    for line in probe(path):
        if line.isdigit():
            found.append(line)
    return found


def digits_of_io(path):
    return list(filter(str.isdigit, probe(path)))


def pure_lazy_forms(names, flag):
    if flag:
        return None
    subprocess.run(names)
    digits = sorted(filter(str.isdigit, names))
    upper = any(map(str.isupper, names))
    first = next(filter(None, map(str.strip, names)), None)
    return digits, upper, first


def plain_io_map(xs, flag):
    if flag:
        return None
    return list(map(functools.partial(run_pair, "a"), xs))
"""

CACHED_IO = """import functools
import subprocess


@functools.lru_cache(maxsize=None)
def home():
    return subprocess.run(["x"])
"""

CACHED_PURE = """from functools import cache


@cache
def twice(n):
    return 2 * n
"""

CACHE_READER = """def read(path):
    with open(path) as f:
        return f.read()


def double(n):
    return 2 * n
"""

CACHED_THROUGH_IMPORT = """import functools
import math
from lib.reader import read


@functools.lru_cache(maxsize=8)
def first_line(path, mtime):
    return read(path).splitlines()[0]
"""

CACHED_THROUGH_PURE_IMPORT = """import functools
import math
from lib.reader import double


@functools.lru_cache(maxsize=8)
def doubled(n):
    return math.floor(double(n))
"""


def python_rows() -> Dict[Tuple[str, str], float]:
    return kinds(design_lint.rows([py("tools/c.py", PYTHON)], EXTRA))


class PythonChoicesTest(unittest.TestCase):
    def test_1_a_pure_value_choice_is_no_decision_one_on_io_is(self) -> None:
        rows = python_rows()
        self.assertNotIn(("mixed", "tools/c.py:pure_value_choice"), rows)
        self.assertNotIn(("mixed", "tools/c.py:pure_ternary"), rows)
        self.assertEqual(3, rows.get(("mixed", "tools/c.py:io_value_choice")))
        self.assertEqual(3, rows.get(("mixed", "tools/c.py:io_ternary")))

    def test_2_a_single_call_loop_over_a_value_is_no_decision_a_guarded_a_fuller_or_an_io_one_is(self) -> None:
        rows = python_rows()
        self.assertNotIn(("mixed", "tools/c.py:single_call_loops"), rows)
        self.assertEqual(4, rows.get(("mixed", "tools/c.py:guarded_loop")))
        self.assertEqual(3, rows.get(("mixed", "tools/c.py:two_call_loop")))
        self.assertEqual(3, rows.get(("mixed", "tools/c.py:other_call_loop")))  # one call, but not on the loop variable
        self.assertEqual(3, rows.get(("mixed", "tools/c.py:loop_over_io")))

    def test_2_the_same_loop_counts_the_same_in_every_spelling(self) -> None:
        rows = python_rows()
        for name in ("loop_form", "comprehension_form", "set_form", "dict_form", "generator_form", "map_form"):
            self.assertNotIn(("mixed", f"tools/c.py:{name}"), rows, name)
        over_io = {rows.get(("mixed", f"tools/c.py:{n}")) for n in ("loop_form_over_io", "comprehension_form_over_io", "map_form_over_io")}
        self.assertEqual({3}, over_io)

    def test_2_a_comprehension_with_an_if_nested_generators_a_filter_or_an_early_stop_still_decides(self) -> None:
        rows = python_rows()
        self.assertEqual(4, rows.get(("mixed", "tools/c.py:comprehension_with_if")))
        self.assertEqual(4, rows.get(("mixed", "tools/c.py:nested_generators")))
        self.assertEqual(5, rows.get(("mixed", "tools/c.py:filtered_map")))
        self.assertEqual(4, rows.get(("mixed", "tools/c.py:early_stop_any")))
        self.assertEqual(3, rows.get(("mixed", "tools/c.py:early_stop_next")))

    def test_2_the_loop_facts_say_which_loops_are_single_call(self) -> None:
        facts = {f.name: f for f in py("tools/c.py", PYTHON).functions}
        self.assertEqual(["loop", "loop"], [c.kind for c in facts["single_call_loops"].choices])
        self.assertEqual([], [c.kind for c in facts["guarded_loop"].choices if c.kind == "loop"])
        self.assertEqual([], [c.kind for c in facts["two_call_loop"].choices if c.kind == "loop"])
        self.assertEqual(("local:probe",), facts["loop_over_io"].choices[0].candidates)

    def test_3_a_higher_order_call_on_io_counts_its_loop_and_condition_one_over_a_pure_function_does_not(self) -> None:
        rows = python_rows()
        self.assertNotIn(("mixed", "tools/c.py:pure_higher_order"), rows)
        self.assertEqual(3, rows.get(("mixed", "tools/c.py:io_filter")))
        self.assertEqual(4, rows.get(("mixed", "tools/c.py:io_any")))
        self.assertEqual(3, rows.get(("mixed", "tools/c.py:io_map")))

    def test_3_a_lazy_higher_order_form_over_io_scores_as_the_loop_it_replaces(self) -> None:
        rows = python_rows()
        for loop, lazy in (("first_answer_loop", "first_answer_lazy"), ("any_answer_loop", "any_answer_partial"),
                           ("any_answer_loop", "any_answer_imported_partial"), ("any_pair_loop", "any_pair_starmap"),
                           ("digits_of_io_loop", "digits_of_io")):
            self.assertEqual(3, rows.get(("mixed", f"tools/c.py:{loop}")), loop)
            self.assertEqual(3, rows.get(("mixed", f"tools/c.py:{lazy}")), lazy)

    def test_3_a_pure_predicate_over_plain_data_and_an_unstopped_single_call_map_stay_free(self) -> None:
        rows = python_rows()
        self.assertNotIn(("mixed", "tools/c.py:pure_lazy_forms"), rows)  # its `if` alone: 2, below the cut
        self.assertNotIn(("mixed", "tools/c.py:plain_io_map"), rows)  # `for x in xs: run_pair("a", x)`, the single-call loop

    def test_3_a_function_handed_to_a_higher_order_call_is_called_for_reach(self) -> None:
        facts = {f.name: f for f in py("tools/c.py", PYTHON).functions}
        self.assertIn("probe", facts["first_answer_lazy"].local_calls)
        self.assertIn("run_pair", facts["any_pair_starmap"].local_calls)

    def test_4_a_module_cache_on_io_is_state_one_on_a_pure_function_is_not(self) -> None:
        io_rows = kinds(design_lint.rows([py("tools/home.py", CACHED_IO)], EXTRA))
        self.assertEqual(1, io_rows.get(("state", "tools/home.py")))
        self.assertNotIn(("state", "tools/twice.py"), kinds(design_lint.rows([py("tools/twice.py", CACHED_PURE)], EXTRA)))
        self.assertEqual(("twice",), py("tools/twice.py", CACHED_PURE).cached)

    def test_4_a_cache_on_a_function_calling_another_files_io_is_state_one_calling_its_pure_function_is_not(self) -> None:
        reader = py("lib/reader.py", CACHE_READER)
        reaching = kinds(design_lint.rows([reader, py("tools/lines.py", CACHED_THROUGH_IMPORT, ("lib/reader.py",))], EXTRA))
        self.assertEqual(1, reaching.get(("state", "tools/lines.py")))
        pure = kinds(design_lint.rows([reader, py("tools/twice.py", CACHED_THROUGH_PURE_IMPORT, ("lib/reader.py",))], EXTRA))
        self.assertNotIn(("state", "tools/twice.py"), pure)
        unmeasured = kinds(design_lint.rows([py("tools/lines.py", CACHED_THROUGH_IMPORT)], EXTRA))
        self.assertNotIn(("state", "tools/lines.py"), unmeasured)  # the import names no measured file: nothing to follow


KOTLIN = """class Sync(private val prefs: Prefs) {
  fun pureChoice(a: Boolean, b: Boolean, c: String?) {
    val x = c ?: "none"
    if (a && b) {
      File(x).readText()
    }
  }
  fun ioChoice(a: Boolean, c: String?) {
    val x = c ?: File("y").readText()
    if (a) {
      File(x).readText()
    }
  }
  fun pureForEach(items: List<String>, names: MutableList<String>) {
    items.filter { it.isNotEmpty() }.forEach { names.add(it) }
    File("x").readText()
  }
  fun ioFilter(items: List<String>) {
    items.filter { File(it).readText().isNotEmpty() }
  }
}
"""

SWIFT = """final class Sync {
  func pureChoice(a: Bool, b: Bool, c: String?) {
    let x = c ?? "none"
    if a && b {
      _ = FileManager.default.contents(atPath: x)
    }
  }
  func ioChoice(a: Bool, c: String?) {
    let x = c ?? String(contentsOfFile: "y")
    if a {
      _ = FileManager.default.contents(atPath: x)
    }
  }
  func ioFilter(items: [String]) {
    _ = items.first(where: { FileManager.default.fileExists(atPath: $0) })
  }
}
"""


class MobileChoicesTest(unittest.TestCase):
    def test_1_a_pure_value_choice_is_no_decision_one_on_io_is(self) -> None:
        for path, modules in (("app/Sync.kt", kotlin(Sync=KOTLIN)), ("app/Sync.swift", swift(Sync=SWIFT))):
            rows = kinds(design_lint.rows(modules.values(), MOBILE_RULES))
            self.assertNotIn(("mixed", f"{path}:Sync.pureChoice"), rows, path)
            self.assertEqual(3, rows.get(("mixed", f"{path}:Sync.ioChoice")), path)

    def test_3_a_closure_on_io_counts_its_loop_and_condition_one_over_pure_values_does_not(self) -> None:
        rows = kinds(design_lint.rows(kotlin(Sync=KOTLIN).values(), MOBILE_RULES))
        self.assertNotIn(("mixed", "app/Sync.kt:Sync.pureForEach"), rows)
        self.assertEqual(3, rows.get(("mixed", "app/Sync.kt:Sync.ioFilter")))
        self.assertEqual(3, kinds(design_lint.rows(swift(Sync=SWIFT).values(), MOBILE_RULES)).get(("mixed", "app/Sync.swift:Sync.ioFilter")))


def swift_function(statement: str) -> Dict[Tuple[str, str], float]:
    """The `mixed` rows of one Swift function whose statement is `statement` (an effect inside its block, so a closure would count)."""
    source = ("final class Sync {\n  func run(pending: [String], items: [String]) {\n    " + statement
              + "\n      _ = FileManager.default.contents(atPath: \"x\")\n    }\n  }\n}\n")
    return kinds(design_lint.rows(swift(Sync=source).values(), MOBILE_RULES))


class MobileHeaderBlockTest(unittest.TestCase):
    """A trailing `{` that opens the statement's own block is no closure call (v0.36.0 read `while let x = xs.first {` as
    `.first { closure }` and added its two decisions); `xs.first { $0.ok }` and `xs.first(where: { ... })` are closure calls."""

    def test_4_a_header_block_is_no_closure_call_for_every_higher_order_name(self) -> None:
        for method in sorted(HIGHER_ORDER_METHODS["swift"]):
            for header in (f"while let change = pending.{method} {{", f"if let change = items.{method} {{",
                           f"switch pending.{method} {{", f"for change in items.{method} {{"):
                with self.subTest(header):
                    plain = swift_function(header.replace(f".{method} {{", ".last {"))
                    self.assertEqual(plain, swift_function(header))

    def test_5_a_closure_call_on_io_still_counts_in_every_spelling(self) -> None:
        for call in ("let hit = pending.first { FileManager.default.fileExists(atPath: $0) }",
                     "let hit = pending.first(where: { FileManager.default.fileExists(atPath: $0) })",
                     "if let hit = pending.first(where: { FileManager.default.fileExists(atPath: $0) }) {",
                     "while let hit = pending.first(where: { FileManager.default.fileExists(atPath: $0) }) {"):
            with self.subTest(call):
                block = "    {" if call.endswith("{") else "    if true {"
                self.assertGreater(sum(swift_function(call + ("" if call.endswith("{") else "\n" + block)).values()),
                                   sum(swift_function("if true {").values()))

    def test_6_kotlin_conditions_keep_their_parentheses_so_a_block_is_no_closure(self) -> None:
        def rows(statement: str) -> Dict[Tuple[str, str], float]:
            source = ("class Sync {\n  fun run(pending: MutableList<String>) {\n    " + statement
                      + "\n      File(\"x\").readText()\n    }\n  }\n}\n")
            return kinds(design_lint.rows(kotlin(Sync=source).values(), MOBILE_RULES))
        self.assertEqual(rows("while (pending.isNotEmpty()) {"), rows("while (pending.size > 0) {"))
        self.assertGreater(sum(rows("pending.first { File(it).exists() }\n    while (true) {").values()),
                           sum(rows("while (true) {").values()))


if __name__ == "__main__":
    unittest.main()
