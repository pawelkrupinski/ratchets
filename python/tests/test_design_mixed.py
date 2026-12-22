#!/usr/bin/env python3
"""The `mixed` rule (a function performing an effect and deciding), over hand-written Python modules: the same-file helpers, the calls
into other measured files (five import forms), the thin dispatches and the effect arms (the rest of the general design rules are in test_design_rules.py)."""
from __future__ import annotations

import unittest
from typing import Dict

from ratchets import design_lint
from ratchets import python_facts
from ratchets.model import Module
from test_design_rules import EXTRA, kinds, py

MIXED = """import subprocess
import git_repo


def decide_and_run(paths):
    for p in paths:
        if p.endswith(".py"):
            subprocess.run(["x", p])


def decide(paths, repo):
    for p in paths:
        if p and repo.exists(p):
            return p


def run_once(argv):
    return subprocess.run(argv) or None


def through_the_adapter(rev):
    if rev:
        return git_repo.Repo.here().show(rev) or ""


def outer(paths):
    def inner(p):
        return subprocess.run(p)
    return [inner(p) for p in paths if p]


def main(argv):
    if argv:
        if argv[0] == "-h":
            return subprocess.run(argv)


class Tool:
    def check(self, argv):
        if argv:
            return subprocess.run(argv) if argv[0] else None
"""


class MixedTest(unittest.TestCase):
    def test_a_function_both_performing_an_effect_and_deciding_is_a_row_valued_its_cyclomatic(self) -> None:
        rows = kinds(design_lint.mixed_rows(py("tools/t.py", MIXED), EXTRA))
        self.assertEqual({("mixed", "tools/t.py:decide_and_run"): 3, ("mixed", "tools/t.py:through_the_adapter"): 3,
                          ("mixed", "tools/t.py:Tool.check"): 3, ("mixed", "tools/t.py:outer"): 3}, rows)

    def test_a_pure_decision_over_an_injected_adapter_an_effect_alone_and_the_composition_root_are_no_row(self) -> None:
        rows = kinds(design_lint.mixed_rows(py("tools/t.py", MIXED), EXTRA))
        for name in ("decide", "run_once", "outer.inner", "main"):
            self.assertNotIn(("mixed", f"tools/t.py:{name}"), rows)

    def test_a_decision_over_a_same_file_io_helper_counts_the_helpers_effect(self) -> None:
        rows = kinds(design_lint.mixed_rows(py("tools/s.py", SAME_FILE), EXTRA))
        self.assertEqual({("mixed", "tools/s.py:collect"): 3, ("mixed", "tools/s.py:deep"): 3,
                          ("mixed", "tools/s.py:Tool.check"): 3}, rows)

    def test_a_thin_io_leaf_a_pure_cycle_and_a_thin_dispatch_over_same_file_helpers_are_no_row(self) -> None:
        rows = kinds(design_lint.mixed_rows(py("tools/s.py", SAME_FILE), EXTRA))
        for name in ("thin_leaf", "looped", "thin", "pure", "Tool.method_named_like_a_builtin", "Tool.sorted"):
            self.assertNotIn(("mixed", f"tools/s.py:{name}"), rows)

    def test_a_functions_local_calls_are_resolved_to_the_same_file_functions_it_reaches(self) -> None:
        facts = {f.name: f for f in py("tools/s.py", SAME_FILE).functions}
        self.assertEqual(frozenset({"_read"}), facts["collect"].local_calls)
        self.assertEqual(frozenset({"Tool._load"}), facts["Tool.check"].local_calls)
        self.assertEqual(frozenset(), facts["Tool.method_named_like_a_builtin"].local_calls)  # `sorted` is the builtin
        self.assertEqual(frozenset({"outer.inner"}), {f.name: f for f in py("tools/t.py", MIXED).functions}["outer"].local_calls)

    def test_an_adapter_modules_own_functions_are_the_leaves(self) -> None:
        self.assertEqual([], design_lint.mixed_rows(py("lib/git_repo.py", MIXED), EXTRA))
        self.assertIn(("mixed", "tools/t.py:decide_and_run"), kinds(design_lint.rows([py("tools/t.py", MIXED)], EXTRA)))

    def test_a_functions_facts_are_its_own_body_and_count_each_boolean_operator(self) -> None:
        facts = {f.name: f for f in py("tools/t.py", MIXED).functions}
        self.assertEqual(({}, 3), (facts["outer"].effects, facts["outer"].cyclomatic))
        self.assertEqual({"process": 1}, facts["outer.inner"].effects)
        self.assertEqual(4, facts["decide"].cyclomatic)
        self.assertEqual(frozenset({"git_repo.Repo.here"}), facts["through_the_adapter"].calls)


    def test_branches_dispatching_on_a_pure_decision_are_not_counted_the_rest_are(self) -> None:
        rows = kinds(design_lint.mixed_rows(py("tools/d.py", DISPATCH), EXTRA))
        expected = {("mixed", f"tools/d.py:{name}"): 3 for name in ("inline", "fat", "computed", "on_effect", "through_helper", "interleaved")}
        if python_facts.MATCH is not None:
            expected[("mixed", "tools/d.py:guarded")] = 3
        self.assertEqual(expected, rows)  # `thin` and `thin_match`: their dispatch's branches left out, below the limit

    def test_a_dispatch_head_carries_its_branches_arms_and_the_effects_before_it(self) -> None:
        facts = {f.name: f for f in py("tools/d.py", DISPATCH).functions}
        head = facts["thin"].dispatch[0]
        self.assertEqual(("plans.decide", 1, (("effect:process",), ())), (head.call, head.branches, head.arms))
        self.assertEqual(("effect:process", "plans.decide"), facts["interleaved"].dispatch[1].before)
        self.assertEqual((), facts["inline"].dispatch)


SAME_FILE = """import subprocess
import plans


def _read(path):
    with open(path) as f:
        return f.read()


def _run(argv):
    return _spawn(argv)


def _spawn(argv):
    return subprocess.run(argv)


def _ping(n):
    return _pong(n - 1) if n else 0


def _pong(n):
    return _ping(n)


def collect(paths):
    out = []
    for p in paths:
        if p.endswith(".py"):
            out.append(_read(p))
    return out


def deep(paths):
    for p in paths:
        if p:
            _run([p])


def looped(n):
    for i in range(n):
        if i:
            _ping(i)


def thin_leaf(path):
    return _read(path)


def thin(paths):
    if not paths:
        return None
    verdict = plans.decide(paths)
    if verdict.run:
        _run(paths)
    else:
        print("skipping")


def pure(paths):
    return [p for p in paths if p and _ping(len(p))]


class Tool:
    def _load(self, path):
        return subprocess.run(path)

    def sorted(self, path):
        return subprocess.run(path)

    def check(self, paths):
        for p in paths:
            if p:
                self._load(p)

    def method_named_like_a_builtin(self, paths):
        for p in paths:
            if p and len(p) > 1:
                return sorted(p)
"""


DISPATCH = """import subprocess
import plans


def thin(paths):
    if not paths:
        return None
    verdict = plans.decide(paths)
    if verdict.run:
        subprocess.run(paths)
    else:
        print(f"skipping {len(paths) * 2}")


def inline(paths):
    if not paths:
        return None
    if paths[0] == "-":
        subprocess.run(paths)


def fat(paths):
    if not paths:
        return None
    if plans.decide(paths):
        subprocess.run(paths)
        subprocess.run(paths)


def computed(paths):
    if not paths:
        return None
    if plans.decide(paths):
        subprocess.run(paths + ["-v"])


def on_effect(paths):
    if not paths:
        return None
    if subprocess.run(paths):
        subprocess.run(paths)


def probe(paths):
    return subprocess.run(paths)


def through_helper(paths):
    if not paths:
        return None
    if probe(paths):
        subprocess.run(paths)


def interleaved(paths):
    if not paths:
        return None
    if plans.decide(paths):
        subprocess.run(paths)
    found = subprocess.run(paths)
    if plans.decide(found):
        subprocess.run(paths)
""" + ("" if python_facts.MATCH is None else """

def thin_match(paths):
    match plans.decide(paths):
        case "run":
            subprocess.run(paths)
        case _:
            pass


def guarded(paths):
    match plans.decide(paths):
        case "run" if paths:
            subprocess.run(paths)
        case _:
            pass
""")


IO_HELPERS = """import subprocess


def run(argv):
    return subprocess.run(argv)


def double(n):
    return 2 * n


class Shell:
    @staticmethod
    def run(argv):
        return subprocess.run(argv)
"""

MIDDLE = """from pkg.io_helpers import run


def go(argv):
    return run(argv)
"""


def deciding(imports: str, call: str) -> str:
    """A function deciding over a call through an import (a loop holding a branch: cyclomatic 3, the limit)."""
    return f"{imports}\n\n\ndef deploy(paths):\n    for p in paths:\n        if p:\n            {call}([p])\n"


HELPERS = "pkg/io_helpers.py"
CYCLE_A = "from pkg.b import pong\n\n\ndef ping(n):\n    return pong(n - 1) if n else 0\n"
CYCLE_B = "from pkg.a import ping\n\n\ndef pong(n):\n    return ping(n)\n"


def mixed_of(*modules: Module) -> Dict[str, float]:
    return {key: n for (kind, key), n in kinds(design_lint.rows(modules, EXTRA)).items() if kind == "mixed"}


class MixedThroughPythonImportsTest(unittest.TestCase):
    """The owner, 2026-12-22: Python's `mixed` follows a call into another measured file, as JS does -- each of the five import
    forms counts; a pure imported function, an unmeasured import and a cycle of pure modules do not."""

    def test_form_1_from_module_import_function(self) -> None:
        caller = py("tools/one.py", deciding("from pkg.io_helpers import run", "run"), (HELPERS,))
        self.assertEqual({"tools/one.py:deploy": 3}, mixed_of(py(HELPERS, IO_HELPERS), caller))

    def test_form_2_import_dotted_module(self) -> None:
        caller = py("tools/two.py", deciding("import pkg.io_helpers", "pkg.io_helpers.run"), (HELPERS,))
        self.assertEqual({"tools/two.py:deploy": 3}, mixed_of(py(HELPERS, IO_HELPERS), caller))

    def test_form_3_from_package_import_module(self) -> None:
        caller = py("tools/three.py", deciding("from pkg import io_helpers", "io_helpers.run"), (HELPERS,))
        self.assertEqual({"tools/three.py:deploy": 3}, mixed_of(py(HELPERS, IO_HELPERS), caller))

    def test_form_4_relative_from_module_import_function(self) -> None:
        caller = py("pkg/four.py", deciding("from .io_helpers import run", "run"))  # the import graph holds no relative edge
        self.assertEqual({"pkg/four.py:deploy": 3}, mixed_of(py(HELPERS, IO_HELPERS), caller))

    def test_form_5_relative_from_package_import_module_one_and_two_dots(self) -> None:
        here = py("pkg/five.py", deciding("from . import io_helpers", "io_helpers.run"))
        up = py("pkg/sub/six.py", deciding("from .. import io_helpers", "io_helpers.run"))
        self.assertEqual({"pkg/five.py:deploy": 3, "pkg/sub/six.py:deploy": 3}, mixed_of(py(HELPERS, IO_HELPERS), here, up))

    def test_a_relative_call_names_the_measured_module_not_an_unmeasured_longer_prefix(self) -> None:
        caller = py("pkg/seven.py", deciding("from . import io_helpers", "io_helpers.Shell.run"))  # Shell.run of io_helpers.py
        self.assertEqual({"pkg/seven.py:deploy": 3}, mixed_of(py(HELPERS, IO_HELPERS), caller))

    def test_followed_transitively_through_a_second_measured_module(self) -> None:
        caller = py("tools/far.py", deciding("from pkg.middle import go", "go"), ("pkg/middle.py",))
        middle = py("pkg/middle.py", MIDDLE, (HELPERS,))
        self.assertEqual({"tools/far.py:deploy": 3}, mixed_of(py(HELPERS, IO_HELPERS), middle, caller))

    def test_a_value_choice_over_an_imported_call_reaching_io_is_a_decision(self) -> None:
        source = ("from pkg.io_helpers import run\n\n\ndef maybe(paths, wanted):\n    for p in paths:\n"
                  "        found = run(p) if wanted else None\n")
        self.assertEqual({"tools/maybe.py:maybe": 3}, mixed_of(py(HELPERS, IO_HELPERS), py("tools/maybe.py", source, (HELPERS,))))

    def test_a_pure_imported_function_is_no_row(self) -> None:
        caller = py("tools/pure.py", deciding("from pkg.io_helpers import double", "double"), (HELPERS,))
        relative = py("pkg/pure.py", deciding("from . import io_helpers", "io_helpers.double"))
        self.assertEqual({}, mixed_of(py(HELPERS, IO_HELPERS), caller, relative))

    def test_an_unmeasured_import_stays_opaque(self) -> None:
        self.assertEqual({}, mixed_of(py("tools/one.py", deciding("from pkg.io_helpers import run", "run"))))
        self.assertEqual({}, mixed_of(py("pkg/four.py", deciding("from .io_helpers import run", "run"))))
        self.assertEqual({}, mixed_of(py("tools/lib.py", deciding("import requests_toolbelt", "requests_toolbelt.run"))))

    def test_a_cycle_of_pure_modules_terminates_and_is_no_row(self) -> None:
        caller = py("tools/loop.py", deciding("from pkg.a import ping", "ping"), ("pkg/a.py",))
        self.assertEqual({}, mixed_of(py("pkg/a.py", CYCLE_A, ("pkg/b.py",)), py("pkg/b.py", CYCLE_B, ("pkg/a.py",)), caller))
