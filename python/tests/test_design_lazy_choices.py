#!/usr/bin/env python3
"""THE `mixed` RULE'S LAZY HIGHER-ORDER SPELLINGS (Python; test_design_choices.py holds the rule's other readings): an effectful
function handed to `map` / `itertools.starmap` / `filter` / `any` / `all` / `next`, directly or through `functools.partial`,
scores as the `for ... if` it replaces -- `next(filter(None, map(read, xs)), None)`, `any(map(functools.partial(io, a), xs))`,
`any(itertools.starmap(functools.partial(io), pairs))`, `filter(pred, read(p))` -- each beside its loop; a pure predicate over
plain data (`sorted(filter(str.isdigit, names))`) and a single-call `map` no early stop consumes stay free. Each reading is
proved red by a mutant of test_design_mutation.py."""
from __future__ import annotations

import unittest
from typing import Dict, Tuple

from ratchets import design_lint
from test_design_rules import EXTRA, kinds, py

LAZY = """import functools
import itertools
import subprocess
from functools import partial


def probe(x):
    return subprocess.run(x)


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


def lazy_rows() -> Dict[Tuple[str, str], float]:
    return kinds(design_lint.rows([py("tools/c.py", LAZY)], EXTRA))


class LazyChoicesTest(unittest.TestCase):
    def test_3_a_lazy_higher_order_form_over_io_scores_as_the_loop_it_replaces(self) -> None:
        rows = lazy_rows()
        for loop, lazy in (("first_answer_loop", "first_answer_lazy"), ("any_answer_loop", "any_answer_partial"),
                           ("any_answer_loop", "any_answer_imported_partial"), ("any_pair_loop", "any_pair_starmap"),
                           ("digits_of_io_loop", "digits_of_io")):
            self.assertEqual(3, rows.get(("mixed", f"tools/c.py:{loop}")), loop)
            self.assertEqual(3, rows.get(("mixed", f"tools/c.py:{lazy}")), lazy)

    def test_3_a_pure_predicate_over_plain_data_and_an_unstopped_single_call_map_stay_free(self) -> None:
        rows = lazy_rows()
        self.assertNotIn(("mixed", "tools/c.py:pure_lazy_forms"), rows)  # its `if` alone: 2, below the cut
        self.assertNotIn(("mixed", "tools/c.py:plain_io_map"), rows)  # `for x in xs: run_pair("a", x)`, the single-call loop

    def test_3_a_function_handed_to_a_higher_order_call_is_called_for_reach(self) -> None:
        facts = {f.name: f for f in py("tools/c.py", LAZY).functions}
        self.assertIn("probe", facts["first_answer_lazy"].local_calls)
        self.assertIn("run_pair", facts["any_pair_starmap"].local_calls)


if __name__ == "__main__":
    unittest.main()
