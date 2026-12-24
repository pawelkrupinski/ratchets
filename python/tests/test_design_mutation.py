#!/usr/bin/env python3
"""THE DESIGN RULE CORE FAILS CLOSED, proved by mutation (movies' design_check_mutation_test.py, lost when movies moved onto this
library, restored): each mutant below is python/ratchets with ONE rule taken out, and the library's design tests (test_design_rules,
test_design_mixed, test_design_languages, test_mobile_facts, test_design_choices' pairs) must FAIL against every one -- a rule whose removal no test notices could silently stop
holding a language. A mutant is applied by exact text; a mutant whose text is not in its file exactly once, or whose mutated file
no longer compiles (a failure that is no test's verdict), fails this test too: the core changed, re-aim the mutant. The mutated
copy is the whole checkout in a scratch directory, so the real tree is never touched.

The 12 mutants of node/js-quality/facts.js are in test_js_facts.py, which runs that extractor under node.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from typing import Dict, List, Sequence, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DESIGN_TESTS = ("tests.test_design_rules", "tests.test_design_mixed", "tests.test_design_languages", "tests.test_mobile_facts",
                "tests.test_design_choices.PythonChoicesTest", "tests.test_design_lazy_choices", "tests.test_design_choices.MobileChoicesTest", "tests.test_design_choices.MobileHeaderBlockTest",
                "tests.test_js_facts.JsFactsTest.test_each_pure_twin_is_no_row_and_each_io_twin_is")
WIDTH = 3  # each run is ~15 s of git-heavy tests: three at a time keep the laptop usable
# name -> (file under python/ratchets, exact text in it, what replaces it)
MUTANTS: Dict[str, Tuple[str, str, str]] = {
    'no suffix rule': ('naming.py', 'out.append(("suffix", key, 1))', 'pass'),
    'no abbreviation rule': ('naming.py', 'out.append(("abbreviation", key, 1))', 'pass'),
    'idioms refused too': ('rules_table.py', 'return set(self.abbreviations) - set(self.idioms)', 'return set(self.abbreviations)'),
    "one file's names clash": ('naming.py', 'and len({p for _, p in orders.values()}) > 1', ''),
    'effects make no collaborator': ('collaborators.py', 'return bool(any(m.effects.values()) or ', 'return bool('),
    'no data guard': ('collaborators.py', ' or carries_logic(m, rules))', ')'),
    'no closure over users': ('collaborators.py', '                found.add(user)\n', '                pass\n'),
    'fan-out counts data': ('collaborators.py', 'return len(m.imports & collaborating)', 'return len(m.imports)'),
    'no databag rule': ('collaborators.py', 'out += [("databag",', 'out += [] and [("databag",'),
    'abstractness over every module (V1)': ('packages.py', 'members = inside & collaborating', 'members = inside'),
    'an introduction freezes what its push brings later': ('design_scopes.py', 'new if introduction.measured is None else introduction.measured', 'new'),
    'an introduction counts the keys the exemptions table keeps': ('design_check.py', 'kept_rows(table, text, design_measure.rows_of(found, run.rules))', 'design_measure.rows_of(found, run.rules)'),
    'no layer rule': ('packages.py', 'if there is not None and there.rank > here.rank:', 'if False:'),
    'no unplaced rule': ('packages.py', 'out.append(("unplaced", source, 1))\n            continue', 'continue'),
    'adapters ignored': ('design_lint.py', 'kind not in allowed', 'True'),
    'files not injected': ('model.py', 'INJECTED_BY_USE = ("files", "storage", "network")', 'INJECTED_BY_USE = ("storage", "network")'),
    'storage not injected': ('model.py', 'INJECTED_BY_USE = ("files", "storage", "network")', 'INJECTED_BY_USE = ("files", "network")'),
    'network not injected': ('model.py', 'INJECTED_BY_USE = ("files", "storage", "network")', 'INJECTED_BY_USE = ("files", "storage")'),
    'no use rows': ('design_lint.py', 'out += [("effect", f"{m.path}:{kind}", direct[kind])', 'out += [] and [("effect", f"{m.path}:{kind}", direct[kind])'),
    'use rows count kinds': ('design_lint.py', 'f"{m.path}:{kind}", direct[kind])', 'f"{m.path}:{kind}", 1)'),
    'python storage not read': ('python_facts.py', '    "storage": ("sqlite3.connect", "dbm.open", "shelve.open", "pymongo.MongoClient"),\n', ''),
    'no state rule': ('design_lint.py', '            out.append(("state", m.path, state))', '            pass'),
    'a reference is an effect': ('python_facts.py', 'kind and (id(node) in called or kind == "env")', 'kind'),
    'the main guard runs at import': ('python_facts.py', 'if isinstance(stmt, DEFINITIONS) or is_main_guard(stmt):', 'if isinstance(stmt, DEFINITIONS):'),
    'a local shadows nothing': ('python_facts.py', 'visible = module - (local_names(fn) - declared)', 'visible = module'),
    'an exemption admits any rise': ('reasons.py', '    if value > limit:', '    if False:'),
    "an exemption's fall goes unrecorded": ('reasons.py', '    if value < limit:', '    if False:'),
    'a loosened limit needs no trailer': ('exemptions.py', '(after is None or after > before)', 'False'),
    'no reason lint': ('exemptions.py', 'out += [f"{kind} {key}: {p}" for p in reason(key, why)]', 'pass'),
    'no optional-boolean rule': ('optional_booleans.py', 'return [(KIND, m.path, m.optional_booleans) for m in modules if m.optional_booleans]', 'return []'),
    'swift optional boolean not read': ('optional_booleans.py', '|\\bOptional\\s*<\\s*Bool\\s*>', ''),
    'kotlin optional boolean not read': ('optional_booleans.py', 'return len(KOTLIN_OPTIONAL_BOOLEAN.findall(code_of(text)))', 'return 0'),
    'scala comments are code': ('optional_booleans.py', '    return SCALA_NOT_CODE.sub(" ", text)', '    return text'),
    'python Optional[bool] not read': ('optional_booleans.py', '        return has_bool(subscript_members(node))', '        return False'),
    'no mixed rule': ('design_lint.py', '        out += mixed_rows(m, rules, shared, reach, reaching_globals)\n', ''),
    "an adapter's global call is no effect": ('design_lint.py', 'frozenset(shared[n] for n in f.global_calls if n in shared)', 'frozenset()'),
    'a global call at load is no import-io': ('design_lint.py', 'sum(n for name, n in m.global_calls_at_load.items() if name in shared)', '0'),
    "a head on an adapter's global dispatches": ('design_lint.py', 'resolved_global(call, shared, reaching_globals)', 'call'),
    "other files' globals not followed": ('design_lint.py', ' + [(owner[n], n) for n in f.global_calls if n in owner]', ''),
    'imported calls not followed': ('design_lint.py', '\n            + [(c.rsplit("#", 1)[0], c.rsplit("#", 1)[1]) for c in f.import_calls]', ''),
    'a reaching global is no effect': ('design_lint.py', 'candidate.startswith(("effect:", "reach:"))', 'candidate.startswith("effect:")'),
    'adapter calls are no effect': ('design_lint.py', ' or any(into_adapter(c, adapters) for c in f.calls)', ''),
    "an adapter's trailing name not matched": ('design_lint.py', ' or a.endswith("." + p)', ''),
    'adapter modules held too': ('design_lint.py', '    if is_adapter(m, rules):\n        return []', '    pass'),
    'composition roots held': ('design_lint.py', 'f.name not in COMPOSITION_ROOTS and ', ''),
    'mixed ignores the limit': ('design_lint.py', ' and decisions >= limit', ''),
    'a fat arm dispatches': ('design_lint.py', 'all(sum(map(is_effect, arm)) <= 1 for arm in head.arms)', 'True'),
    'IO between heads dispatches': ('design_lint.py', '\n                and not (index and any(map(is_effect, head.before))))', ')'),
    "a local helper's IO decides": ('design_lint.py', 'return candidate[len("local:"):] in effectful_locals', 'return False'),
    'same-file calls not followed': ('design_lint.py', '                found.add(caller)\n', '                pass\n'),
    'a bare call skips enclosing defs': ('python_facts.py', 'return (*(f"{scope}.{head.id}" for scope in reversed(scopes)), head.id)', 'return (head.id,)'),
    'self calls not resolved': ('python_facts.py', 'receiver = owner if head.value.id in ("self", "cls") and owner else head.value.id', 'receiver = head.value.id'),
    'a bare call may name a method': ('python_facts.py', 'visit(child, f"{prefix}{child.name}.", scopes, prefix + child.name)', 'visit(child, f"{prefix}{child.name}.", (*scopes, prefix + child.name), prefix + child.name)'),
    'a guarded case dispatches': ('python_facts.py', ' or any(c.guard is not None for c in cases)', ''),
    "an arm's computation is straight": ('python_facts.py', '    return all(map(plain, body))', '    return True'),
    'nested defs folded in': ('python_facts.py', 'if not isinstance(node, (*FUNCTIONS, ast.ClassDef)):', 'if True:'),
    'boolean operators no decision': ('python_facts.py', '    return count + sum(len(n.values) - 1 for n in nodes if isinstance(n, ast.BoolOp))', '    return count'),
    'python adapter calls not read': ('python_facts.py', 'return frozenset(name for name in found if name)', 'return frozenset()'),
    'split credits any collaborator': ('splits.py', 'out = [f"{importer} gained {other}, no piece of {x}" for other in sorted(gained - set(pieces))]', 'out: List[str] = []'),
    'split credits names x never held': ('splits.py', 'foreign = read_from(after, piece) - (moved & read_from(before, x))', 'foreign: Set[str] = set()'),
    'split excuses any kind': ('splits.py', 'if kind != "fanout":', 'if False:'),
    'split credits names the importer never read from x': ('splits.py', '- (moved & read_from(before, x))', '- moved'),
    'split takes a piece it cannot find': ('splits.py', 'if x is None or None in pieces:', 'if x is None:'),
    'split ignores the rise count': ('splits.py', 'if fanout[1] - fanout[0] > len(gained & set(pieces)):', 'if False:'),
    # the choices (model.Choice, the owner, 2026-12-22): each reading taken out fails its pair in test_design_choices
    'a pure value choice decides': ('design_lint.py', 'free = sum(c.branches for c, reaches in zip(f.choices, reaching) if c.kind in (VALUE, LOOP) and not reaches)', 'free = 0'),
    'a pure single-call loop decides': ('design_lint.py', 'if c.kind in (VALUE, LOOP) and not', 'if c.kind == VALUE and not'),
    'a value choice on IO is free': ('design_lint.py', 'if c.kind in (VALUE, LOOP) and not reaches)', 'if c.kind in (VALUE, LOOP))'),
    'a higher-order call hides its IO': ('design_lint.py', 'hidden = sum(c.branches for c, reaches in zip(f.choices, reaching) if c.kind == HIGHER_ORDER and reaches)', 'hidden = 0'),
    'a higher-order call over a pure function counts': ('design_lint.py', 'if c.kind == HIGHER_ORDER and reaches)', 'if c.kind == HIGHER_ORDER)'),
    'an IO cache is no state': ('design_lint.py', 'return tuple(name for name in m.cached if (m.path, name) in reach)', 'return ()'),
    'any cache is state': ('design_lint.py', 'for name in m.cached if (m.path, name) in reach)', 'for name in m.cached)'),
    'a measured function called in a JS choice reaches nothing': ('design_lint.py', 'return (f"reach:{module}#{name}",) if (module, name) in reach else ()', 'return ()'),
    'python calls through an import not followed': ('design_lint.py', 'callees(m.path, f, owner) + followed_imports(m, f, follow_imports)', 'callees(m.path, f, owner)'),
    'mixed judges the reach without python imports': ('design_lint.py', '    reach = reaching_through_imports(found, rules, shared)', '    reach = reaching(found, rules, shared)'),
    'relative imports bind no name': ('python_facts.py', 'if isinstance(node, ast.ImportFrom) and (node.module or node.level):', 'if isinstance(node, ast.ImportFrom) and node.module and not node.level:'),
    'relative imports resolve to nothing': ('design_lint.py', 'return relative_functions(m.path, call)', 'return []'),
    'a relative import climbs no directory': ('design_lint.py', 'for _ in range(level - 1):', 'for _ in range(0):'),
    'a python choice over an imported call reaches nothing': ('design_lint.py', 'return found[0] if found else candidate', 'return candidate'),
    'any imported python call is an effect': ('design_lint.py', 'if effectful(through_globals(f, shared or {}), adapters):', 'if effectful(through_globals(f, shared or {}), adapters) or followed_imports(m, f, follow_imports):'),
    'a guarded loop is single-call': ('python_choices.py', '        return self.call_on(node.body[0].value, {n.id', '        return True or self.call_on(node.body[0].value, {n.id'),
    'a comprehension is never the single-call loop': ('python_choices.py', 'if self.single_call_comprehension(node):', 'if False:'),
    'a comprehension with an if is single-call': ('python_choices.py', 'if len(node.generators) != 1 or generator.ifs:', 'if len(node.generators) != 1:'),
    'nested generators are single-call': ('python_choices.py', 'if len(node.generators) != 1 or generator.ifs:', 'if generator.ifs:'),
    'an early stop is a plain loop': ('python_choices.py', 'None if id(n) in stopped and self.single_call_comprehension(n) else self.choice_of(n, id(n) in stopped)', 'self.choice_of(n, id(n) in stopped)'),
    'a function passed by name is never called': ('python_choices.py', 'return self.operands([*walked([reference]), called(reference)])', 'return self.operands(walked([reference]))'),
    "a choice's local calls reach nothing": ('python_choices.py', ', *sorted(f"local:{n}" for n in local if n))', ', *())'),
    'a partial hides its function': ('python_choices.py', 'and resolved(function.func, names, qualified) == PARTIAL:', 'and False:'),
    'starmap is no higher-order call': ('python_choices.py', 'IMPORTED_HIGHER_ORDER = {"itertools.starmap": "starmap"}', 'IMPORTED_HIGHER_ORDER: Dict[str, str] = {}'),
    'a stopped map is the single-call loop': ('python_choices.py', 'and self.single_call_function(function) and not stopped:', 'and self.single_call_function(function):'),
    "a filter's values are not read": ('python_choices.py', '(*tests, *self.operands(walked(call.args[1:]))))', 'tests)'),
    'a handed function is not called': ('python_facts.py', 'calling = [*own, *python_choices.handed_calls(own, names, dotted)]', 'calling = own'),
    'python choices not read': ('python_facts.py', 'choices=python_choices.Reader(names, candidates, plain_value, dotted).choices(own)),', '),'),
    'mobile value choices not read': ('mobile_choices.py', '        if operators:\n', '        if False:\n'),
    'mobile closures not read': ('mobile_choices.py', '        if m.group(1) in methods and not (', '        if False and not ('),
    'swift header block read as a closure': ('mobile_choices.py', ' and not ("(" not in m.group(0) and _opens_statement_block(language, body, m.end() - 1))', ''),
    'js choices not read': ('design_js.py', 'tuple(choice_of(c) for c in f.get("choices") or ())', '()'),
    'python references not read': ('python_facts.py', 'out.update((".".join(parts[:i]), parts[i]) for i in range(1, len(parts)))', 'pass'),
}


def scratch_copy(root: str) -> str:
    """The checkout (no .git, no node_modules) copied into `root`; its python/ directory."""
    shutil.copytree(ROOT, root, dirs_exist_ok=True, ignore=shutil.ignore_patterns(".git", "node_modules", "__pycache__", "jvm"))
    return os.path.join(root, "python")


def mutate(python_dir: str, file: str, old: str, new: str) -> None:
    full = os.path.join(python_dir, "ratchets", file)
    with open(full, encoding="utf-8") as handle:
        text = handle.read()
    if text.count(old) != 1:
        raise AssertionError(f"mutant text not in {file} exactly once ({text.count(old)}x): {old!r}")
    mutated = text.replace(old, new)
    compile(mutated, full, "exec")  # a SyntaxError here is a stale mutant, not a kill
    with open(full, "w", encoding="utf-8") as handle:
        handle.write(mutated)


def run_tests(python_dir: str, tests: Sequence[str]) -> Tuple[int, str]:
    """The `tests` (-f: the first failure ends the run) against the copy's own ratchets package."""
    env = {**os.environ, "PYTHONPATH": os.pathsep.join((".", "tests")), "PYTHONDONTWRITEBYTECODE": "1"}
    done = subprocess.run([sys.executable, "-B", "-m", "unittest", "-f", *tests], cwd=python_dir, env=env,
                          capture_output=True, text=True, timeout=600)
    return done.returncode, done.stdout + done.stderr


def run_mutant(mutant: Tuple[str, str, str], tests: Sequence[str]) -> Tuple[int, str]:
    """The `tests` run against a fresh copy with the one `mutant` (file, exact text, replacement) applied."""
    file, old, new = mutant
    with tempfile.TemporaryDirectory() as root:
        python_dir = scratch_copy(root)
        mutate(python_dir, file, old, new)
        return run_tests(python_dir, tests)


def mutant_run(name: str) -> Tuple[int, str]:
    return run_mutant(MUTANTS[name], DESIGN_TESTS)


class DesignMutationTest(unittest.TestCase):
    def test_the_design_tests_pass_against_the_unmutated_copy(self) -> None:
        with tempfile.TemporaryDirectory() as root:
            code, output = run_tests(scratch_copy(root), DESIGN_TESTS)
        self.assertEqual(0, code, output)
        self.assertIn("OK", output.splitlines()[-1], output)

    def test_the_design_tests_fail_against_every_mutant(self) -> None:
        names: List[str] = list(MUTANTS)
        with ThreadPoolExecutor(max_workers=WIDTH) as pool:
            results = dict(zip(names, pool.map(mutant_run, names)))
        survivors = [name for name, (code, _) in results.items() if code == 0]
        self.assertEqual([], survivors, "mutants the design tests do not catch")
        # a failure that is no test's verdict (the package no longer imports) kills nothing
        unjudged = [name for name, (_, output) in results.items() if "FAIL:" not in output and "ERROR:" not in output]
        self.assertEqual([], unjudged, "mutants whose run failed without a failing test")
        print(f"design mutation: {len(results)} mutants, all killed", file=sys.stderr)


if __name__ == "__main__":
    unittest.main()
