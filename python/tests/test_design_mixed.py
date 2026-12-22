#!/usr/bin/env python3
"""The `mixed` rule (a function performing an effect and deciding), over hand-written Python modules: the same-file helpers, the
thin dispatches and the effect arms (the rest of the general design rules are in test_design_rules.py)."""
from __future__ import annotations

import unittest

from ratchets import design_lint
from ratchets import python_facts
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
