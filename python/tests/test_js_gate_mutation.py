#!/usr/bin/env python3
"""THE JS/TS GATE HOLDS, proved by mutation (movies' js-quality-ratchet-mutation-test.sh, replaced when movies moved onto this gate):
each mutant below is python/ratchets with ONE check of the gate or its engine taken out, and test_js_gate_verdicts must FAIL against
every one -- a check whose removal no test notices could silently stop gating and let the production JS/TS grow unreviewed. A mutant
is applied by exact text; a mutant whose text is not in its file exactly once, or whose mutated file no longer compiles (a failure
that is no test's verdict), fails this test too: the gate changed, re-aim the mutant. The mutated copy is the whole checkout in a
scratch directory, so the real tree is never touched."""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from typing import Dict, List, Tuple

from test_design_mutation import mutate, scratch_copy

VERDICT_TESTS = ("tests.test_js_gate_verdicts",)
WIDTH = 3
# name -> (file under python/ratchets, exact text in it, what replaces it)
MUTANTS: Dict[str, Tuple[str, str, str]] = {
    'the gate is gone: no violation fails': ('baseline_ratchet.py', 'say_lines(f"{spec.title} GREW past {spec.baseline}:", violations(spec, current, baseline, renames), spec.hint),', 'False,'),
    'a frozen row rising passes': ('baseline_ratchet.py', 'if value > base[key]:', 'if False:'),
    'a new key past the limit passes': ('baseline_ratchet.py', 'elif value > limit and not credited(key, value):', 'elif False and not credited(key, value):'),
    "the measure's limit is not compared": ('baseline_ratchet.py', 'if limit_of(current, kind) > limit:', 'if False:'),
    'tests and scripts are gated too': ('js_quality.py', 'lambda p: p.startswith(production) or p + "/" in production', 'lambda p: True'),
    'a directory key is not production': ('js_quality.py', ' or p + "/" in production', ' or False'),
    'a raised limit is no growth': ('baseline_ratchet.py', 'if old_limit is not None and new_limit > old_limit:', 'if False:'),
    'an added or raised row is no growth': ('baseline_ratchet.py', 'if value > before.get(key, allowed) and not carried(key, value, before, after, renames)]', 'if False and not carried(key, value, before, after, renames)]'),
    'an unrecorded fall passes (THE FALL LOCK)': ('baseline_ratchet.py', '    if not down:\n', '    if True:\n'),
    'update keeps no production row': ('baseline_ratchet.py', 'for key, value in sorted(of_kind(spec, current, kind).items())]', 'for key, value in []]'),
    'a malformed row is skipped': ('baseline_ratchet.py', 'raise ValueError(f"line {n}: not `kind<TAB>key<TAB>value`: {line!r}") from None', 'continue'),
}


def run_verdict_tests(python_dir: str) -> Tuple[int, str]:
    env = {**os.environ, "PYTHONPATH": os.pathsep.join((".", "tests")), "PYTHONDONTWRITEBYTECODE": "1"}
    done = subprocess.run([sys.executable, "-B", "-m", "unittest", "-f", *VERDICT_TESTS], cwd=python_dir, env=env,
                          capture_output=True, text=True, timeout=600)
    return done.returncode, done.stdout + done.stderr


def mutant_run(name: str) -> Tuple[int, str]:
    file, old, new = MUTANTS[name]
    with tempfile.TemporaryDirectory() as root:
        python_dir = scratch_copy(root)
        mutate(python_dir, file, old, new)
        return run_verdict_tests(python_dir)


class JsGateMutationTest(unittest.TestCase):
    def test_the_verdict_tests_pass_against_the_unmutated_copy(self) -> None:
        with tempfile.TemporaryDirectory() as root:
            code, output = run_verdict_tests(scratch_copy(root))
        self.assertEqual(0, code, output)

    def test_the_verdict_tests_fail_against_every_mutant(self) -> None:
        names: List[str] = list(MUTANTS)
        with ThreadPoolExecutor(max_workers=WIDTH) as pool:
            results = dict(zip(names, pool.map(mutant_run, names)))
        self.assertEqual([], [name for name, (code, _) in results.items() if code == 0], "mutants the verdict tests do not catch")
        unjudged = [name for name, (_, output) in results.items() if "FAIL:" not in output and "ERROR:" not in output]
        self.assertEqual([], unjudged, "mutants whose run failed without a failing test")



if __name__ == "__main__":
    unittest.main()
