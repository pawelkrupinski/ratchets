"""THE JS EXTRACTOR (node/js-quality/facts.js) run under node over a fixture, and proved by mutation (its choices too, through the
`mixed` rule: CHOICES_FIXTURE): movies' JsFactsTest and the
12 facts.js mutants of its design_check_mutation_test.py (deleted in movies 3013483a8d), restored. Each mutant takes ONE reading
out of a scratch copy of facts.js, and the facts read from the fixture must then differ from the unmutated ones (a mutant whose
text is not in facts.js exactly once is stale: re-aim it)."""
from __future__ import annotations

import json
import os
import pathlib
import shutil
import subprocess
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable, Dict, List, Tuple

from ratchets import design_js
from ratchets import design_lint
from ratchets import rules_table
from ratchets.js_tools import Toolchain
from test_design_rules import EXTRA, kinds

FACTS = pathlib.Path(__file__).resolve().parents[2] / "node" / "js-quality" / "facts.js"
DRIVER = "const { measureFacts } = require(process.argv[2]);\nconst files = JSON.parse(process.argv[3]);\n" \
         "console.log(JSON.stringify(measureFacts(Object.keys(files), new Map(Object.entries(files)))));\n"
FIXTURE = {
    "src/lib.js": "export function helper() { return 1; }\nexport const other = 2;\n",
    "src/page.ts": """import { helper, other } from './lib.js';
import * as whole from './lib.js';
let count = 0;
export function bump(): number { count += 1; return helper(); }
export function clock(): number { return Date.now(); }
export function net() { return fetch('/x'); }
export function store() { return localStorage.getItem('k'); }
export function viaWhole() { return whole.helper(); }
export function decisions(a: number, b: number) { if (a && b) { return 1; } return 0; }
export function ref() { return other; }
export function flag(x: boolean | null, y?: boolean) { return x; }
export function bare() { sendRequest('/x'); }
export function shadowed(sendRequest: () => void) { sendRequest(); }
export function armComputes(x: number) { if (decide(x)) { return x ? 1 : 2; } return 0; }
export function armStraight(x: number) { if (decide(x)) { return 1; } return 0; }
""",
}
# per function: effects, modules called, imported calls, free bare calls, cyclomatic, dispatch heads
EXPECTED_FUNCTIONS = {
    "bump": ({}, ["src/lib.js"], ["src/lib.js#helper"], [], 1, 0),
    "clock": ({"clock": 1}, [], [], [], 1, 0),
    "net": ({"network": 1}, [], [], ["fetch"], 1, 0),
    "store": ({"storage": 1}, [], [], [], 1, 0),
    "viaWhole": ({}, ["src/lib.js"], ["src/lib.js#helper"], [], 1, 0),
    "decisions": ({}, [], [], [], 3, 0),
    "ref": ({}, [], [], [], 1, 0),  # `other` is a plain constant: no call into lib.js
    "flag": ({}, [], [], [], 1, 0),
    "bare": ({}, [], [], ["sendRequest"], 1, 0),
    "shadowed": ({}, [], [], [], 1, 0),
    "armComputes": ({}, [], [], ["decide"], 3, 0),
    "armStraight": ({}, [], [], ["decide"], 2, 1),
}
EXPECTED = {"state": ["count"], "optionalBooleans": 2, "references": [["src/lib.js", "helper"], ["src/lib.js", "other"]],
            "functions": EXPECTED_FUNCTIONS}
# name -> (exact text in one of the facts*.js files, what replaces it)
MUTANTS: Dict[str, Tuple[str, str]] = {
    "js state not read": ("if (name) written.add(name);", ";"),
    "js network not read": ("['network', ['fetch', 'XMLHttpRequest', 'WebSocket', 'EventSource', 'navigator.sendBeacon']],", ""),
    "js storage not read": ("['storage', ['localStorage', 'sessionStorage', 'indexedDB', 'document.cookie']],", ""),
    "js clock not read": ("['clock', ['Date.now', 'performance.now']],", ""),
    "js optional boolean not read": ("if (present.length < kinds.length && present.join() === 'TSBooleanKeyword') count += 1;", ";"),
    "js imported calls not read": ("if (imported) here.importCalls.add(imported);", ";"),
    "a shadowed global is an adapter's": (" && !scopes.some((s) => s.has(name));", ";"),
    "a js arm's computation is straight": ("return rule ? rule(e) : false;", "return rule ? rule(e) : true;"),
    "js function effects not read": ("if (effect) here.effects[effect] = (here.effects[effect] || 0) + 1;", ";"),
    "js adapter calls not read": ("here.calls.add(bound.module);", ";"),
    "js decisions not counted": ("here.cyclomatic += decisionsAt(node);", ";"),
    "js references not read": ("if (reference) found.set(JSON.stringify(reference), reference);", ";"),
}


def facts_of(facts_js: str, work: str, files: Dict[str, str]) -> List[Dict[str, Any]]:
    """What `facts_js` reads from `files` (path -> text), every file's facts (a crash or an unparsed file raises)."""
    toolchain = Toolchain.here()
    driver = os.path.join(work, "driver.js")
    with open(driver, "w", encoding="utf-8") as handle:
        handle.write(DRIVER)
    done = subprocess.run(["node", driver, facts_js, json.dumps(files)], env=dict(toolchain.node_env(toolchain.ensure())),
                          capture_output=True, text=True, timeout=120)
    if done.returncode != 0:
        raise AssertionError(f"facts.js did not run: {done.stderr}")
    measured = json.loads(done.stdout)
    assert not measured["unparsed"], measured["unparsed"]
    return measured["facts"]


def read_facts(facts_js: str, work: str) -> Dict[str, object]:
    """What `facts_js` reads from FIXTURE's page.ts: the summary EXPECTED has the shape of (a crash raises)."""
    page = next(f for f in facts_of(facts_js, work, FIXTURE) if f["path"] == "src/page.ts")
    return {"state": page["state"], "optionalBooleans": page["optionalBooleans"], "references": page["references"],
            "functions": {f["name"]: (f["effects"], f["calls"], f["importCalls"], f["globalCalls"], f["cyclomatic"], len(f["dispatch"]))
                          for f in page["functions"]}}


def normal(summary: object) -> object:
    return json.loads(json.dumps(summary))  # tuples as lists, as the expectation compares


def mutated(scratch: str, old: str, new: str) -> None:
    """The one facts*.js file of `scratch` holding `old` exactly once, with `new` in its place."""
    holders = [path for path in sorted(pathlib.Path(scratch).glob("facts*.js")) if path.read_text(encoding="utf-8").count(old) == 1]
    if len(holders) != 1:
        raise AssertionError(f"mutant text not exactly once in exactly one facts*.js: {old!r}")
    holders[0].write_text(holders[0].read_text(encoding="utf-8").replace(old, new), encoding="utf-8")


def with_mutant(old: str, new: str, read: Callable[[str, str], object]) -> object:
    """What `read(facts.js, work)` answers over a scratch copy of the extractor with `new` in place of `old` (a crash: said)."""
    with tempfile.TemporaryDirectory() as work:
        scratch = os.path.join(work, "js-quality")
        shutil.copytree(FACTS.parent, scratch, ignore=shutil.ignore_patterns("node_modules"))
        mutated(scratch, old, new)
        try:
            return read(os.path.join(scratch, "facts.js"), work)
        except AssertionError as crash:
            return f"crashed: {crash}"


def mutant_reads(name: str) -> object:
    old, new = MUTANTS[name]
    return with_mutant(old, new, lambda facts_js, work: normal(read_facts(facts_js, work)))





# THE CHOICES (facts_choices.js; the `mixed` rule's model.Choice, the owner, 2026-12-22): for each JS reading a function that must
# not count and its twin that must, through design_lint (test_design_choices.py holds the Python, Swift and Kotlin pairs)
CHOICES_FIXTURE = {
    "src/lib.js": "export function probe(x) { return fetch(x); }\nexport function pure(x) { return x; }\n",
    "src/page.js": """import { probe, pure } from './lib.js';
export function pureChoice(argv, d) {
  if (d === null || !d.ok) { return fetch(argv ? argv : 'x'); }
}
export function ioChoice(argv, d) {
  if (d === null || !probe(d)) { return fetch(argv); }
}
export function singleCallLoops(paths, flag) {
  if (flag) { return null; }
  for (const p of paths) fetch(p);
  for (const q of paths) { q.close(); }
}
export function guardedLoop(paths, flag) {
  if (flag) { return null; }
  for (const p of paths) { if (p) fetch(p); }
}
export function loopOverIo(paths, flag) {
  if (flag) { return null; }
  for (const p of probe(paths)) fetch(p);
}
export function pureHigherOrder(argv) {
  const names = argv.map((a) => a.toUpperCase());
  const found = argv.find((a) => pure(a));
  argv.forEach((a) => fetch(a));
  return fetch([names, found, argv.some((a) => a.ok)]);
}
export function ioFind(argv) {
  const binary = argv.find(probe);
  return fetch(binary);
}
export function ioForEach(argv) {
  argv.forEach((a) => { if (a) fetch(a); });
}
""",
}
# the pure twins (pureChoice, singleCallLoops, pureHigherOrder) are no row
CHOICES_EXPECTED = {("mixed", "src/page.js:ioChoice"): 3, ("mixed", "src/page.js:guardedLoop"): 4, ("mixed", "src/page.js:loopOverIo"): 3,
                    ("mixed", "src/page.js:ioFind"): 3, ("mixed", "src/page.js:ioForEach"): 3}
# name -> (exact text in one of the facts*.js files, what replaces it): each takes one reading of the choices out
CHOICE_MUTANTS: Dict[str, Tuple[str, str]] = {
    "js value choices not read": ("if (node.type === 'ConditionalExpression' || node.type === 'LogicalExpression') {", "if (false) {"),
    "js single-call loops not read": ("if (isSingleCallLoop(node)) return", "if (false) return"),
    "js higher-order calls not read": ("return node.type === 'CallExpression' ? higherOrderChoice(node, context) : null;", "return null;"),
    "js a measured function's call no candidate": ("const out = imported ? [`call:${imported}`] : [];", "const out = [];"),
    "js a guarded loop is single-call": ("return only.type === 'ExpressionStatement' && callOn(only.expression, names);", "return true;"),
}


def choice_rows(facts_js: str, work: str) -> Dict[Tuple[str, str], float]:
    """The `mixed` rows of CHOICES_FIXTURE, its facts read by `facts_js`."""
    return mixed_rows_of(facts_of(facts_js, work, CHOICES_FIXTURE))


def mixed_rows_of(facts: List[Dict[str, Any]]) -> Dict[Tuple[str, str], float]:
    """The `mixed` rows design_lint judges over the extractor's facts (the import graph is the report's: none needed here)."""
    modules = design_js.modules_of(json.dumps([{**f, "imports": []} for f in facts]), set())
    return {k: v for k, v in kinds(design_lint.rows(modules.values(), EXTRA)).items() if k[0] == "mixed"}


def in_scratch(read: Callable[[str], object]) -> object:
    """What `read(work)` answers in a scratch directory removed after."""
    with tempfile.TemporaryDirectory() as work:
        return read(work)



def choice_mutant_rows(name: str) -> object:
    old, new = CHOICE_MUTANTS[name]
    return with_mutant(old, new, choice_rows)


# module loading in both forms (no call), and the same calls made as the module loads
LOADING = {
    "src/required.js": "const { readFile } = require('node:fs/promises');\nconst net = require('node:net');\n"
                       "module.exports = (p) => readFile(p);\n",
    "src/imported.mjs": "import { readFile } from 'node:fs/promises';\nimport * as net from 'node:net';\n"
                        "export const read = (p) => readFile(p);\n",
    "src/required-calls.js": "const { readFileSync } = require('node:fs');\nconst fs = require('node:fs');\n"
                             "const later = require('node:fs').promises;\nreadFileSync('a');\nfs.writeFileSync('b', '');\n"
                             "later.readFile('c');\nrequire('node:fs').statSync('d');\n",
    "src/imported-calls.mjs": "import { readFileSync, promises as later } from 'node:fs';\nimport * as fs from 'node:fs';\n"
                              "readFileSync('a');\nfs.writeFileSync('b', '');\nlater.readFile('c');\nfs.promises.stat('d');\n",
}


# `node:net`'s address checks are pure, in every way of loading them; a socket or a server beside one is still network
PURE_NET = {
    "src/named.ts": "import { isIP, isIPv4 as v4, isIPv6 } from 'node:net';\nexport const f = (h) => isIP(h) || v4(h) || isIPv6(h);\n"
                    "export const loaded = isIP('1');\n",
    "src/namespace.mjs": "import * as net from 'net';\nexport const f = (h) => net.isIP(h);\nnet.isIPv4('1');\n",
    "src/default.mjs": "import net from 'node:net';\nexport const f = (h) => net.isIPv6(h);\n",
    "src/required.js": "const { isIP } = require('node:net');\nconst net = require('net');\nconst v4 = require('node:net').isIPv4;\n"
                       "const f = (h) => isIP(h) || net.isIPv6(h) || v4(h) || require('net').isIP(h);\nisIP('1');\n",
}
IO_NET = {
    "src/named.ts": "import { isIP, connect } from 'node:net';\nexport const f = (h) => isIP(h) && connect(h);\n",
    "src/namespace.mjs": "import * as net from 'net';\nexport const f = (h) => net.isIP(h) && net.connect(h);\n",
    "src/passed.mjs": "import net from 'node:net';\nexport const f = (use) => use(net);\n",
    "src/required.js": "const { createServer } = require('node:net');\nconst f = () => createServer();\ncreateServer();\n",
}


NetFacts = Dict[str, Tuple[Dict[str, int], int, Dict[str, Dict[str, int]]]]


def scratch_facts(files: Dict[str, str]) -> List[Dict[str, Any]]:
    """`facts_of` over the extractor as it is, in a scratch directory."""
    found = in_scratch(lambda work: facts_of(str(FACTS), work, files))
    assert isinstance(found, list)
    return found


def net_summary(facts: List[Dict[str, Any]]) -> NetFacts:
    """Each file's (effects, import-time IO, each function's effects)."""
    return {f["path"]: (f["effects"], f["importIo"], {g["name"]: g["effects"] for g in f["functions"]}) for f in facts}


def loaded_effects(found: NetFacts) -> Dict[str, Tuple[Dict[str, int], int]]:
    return {path: (effects, io) for path, (effects, io, _) in found.items()}


def effectful_functions(found: NetFacts) -> List[Tuple[str, str]]:
    return [(path, name) for path, (_, _, functions) in found.items() for name, effects in functions.items() if effects]


def network_counts(found: NetFacts) -> Dict[str, Tuple[int, int]]:
    """Each file's network effects, then those of its function `f`."""
    return {path: (effects.get("network", 0), functions["f"].get("network", 0)) for path, (effects, _, functions) in found.items()}


def mixed_keys(facts: List[Dict[str, Any]], rules: rules_table.Rules) -> List[str]:
    modules = design_js.modules_of(json.dumps([{**f, "imports": []} for f in facts]), set())
    return sorted(key for kind, key in kinds(design_lint.rows(modules.values(), rules)) if kind == "mixed")


# a boolean that may be absent is three-state; a union of values that also takes a boolean is not
UNIONS = {
    "src/flags.ts": "export type A = boolean | null;\nexport type B = boolean | undefined;\nexport type C = null | boolean | undefined;\n",
    "src/values.ts": "export type Part = string | number | boolean | null | undefined;\nexport type Mixed = boolean | 'mixed' | undefined;\n"
                     "export function show(value: string | boolean | null) { return value; }\n",
}


# an adapter's plain constants (a regex, a string, a number) are values: reading one is no call into it; its functions and
# the objects it exports are
CONSTANTS = {
    "src/io.js": "export const SHA = /^[0-9a-f]+$/;\nexport const NAME = 'tool';\nconst LIMIT = -1;\nexport { LIMIT };\n"
                 "export const client = { get: (u) => fetch(u) };\nexport function run(x) { return fetch(x); }\n",
    "src/pure.js": "import { SHA, NAME, LIMIT as most } from './io.js';\nimport * as io from './io.js';\n"
                   "export function named(refs, a) { if (a && refs) { return refs.every((r) => SHA.test(r)) ? NAME : most; } return 0; }\n"
                   "export function whole(r, a) { if (a && r) { return io.SHA.test(r) ? io.NAME : io.LIMIT; } return 0; }\n",
    "src/effect.js": "import { SHA, client, run } from './io.js';\nimport * as io from './io.js';\n"
                     "export function call(r, a) { if (a && SHA.test(r)) { return run(r) ? 1 : 2; } return 0; }\n"
                     "export function object(r, a) { if (a && r) { return client.get(r) ? 1 : 2; } return 0; }\n"
                     "export function member(r, a) { if (a && r) { return io.run(r) ? 1 : 2; } return 0; }\n"
                     "export function passed(use, a) { if (a && use) { return use(io) ? 1 : 2; } return 0; }\n",
}
IO_RULES = rules_table.parse("limit\tmixed-cyclomatic\t3\tjs\nadapter\tjs\tsrc/io.js\tnetwork")


def loading_of(work: str) -> Dict[str, Tuple[int, Dict[str, int]]]:
    return {f["path"]: (f["importIo"], f["effects"]) for f in facts_of(str(FACTS), work, LOADING)}


@unittest.skipUnless(shutil.which("node") and shutil.which("npm"), "node and npm are needed to run facts.js")
class JsFactsTest(unittest.TestCase):
    def test_the_extractor_reads_state_effects_calls_decisions_references_and_optional_booleans(self) -> None:
        self.assertEqual(normal(EXPECTED), normal(in_scratch(lambda work: read_facts(str(FACTS), work))))

    def test_every_mutant_of_the_extractor_changes_what_it_reads(self) -> None:
        names: List[str] = list(MUTANTS)
        with ThreadPoolExecutor(max_workers=3) as pool:
            reads = dict(zip(names, pool.map(mutant_reads, names)))
        survivors = [name for name, read in reads.items() if read == normal(EXPECTED)]
        self.assertEqual([], survivors, "mutants the fixture does not catch")

    def test_loading_a_module_is_no_io_at_import_in_either_form_and_calling_it_is(self) -> None:
        found = in_scratch(loading_of)
        assert isinstance(found, dict)
        self.assertEqual({"src/required.js": 0, "src/imported.mjs": 0, "src/required-calls.js": 4, "src/imported-calls.mjs": 4},
                         {path: io for path, (io, _) in found.items()})
        self.assertEqual(found["src/required.js"][1], found["src/imported.mjs"][1])  # `effect` reads the two forms alike

    def test_node_nets_address_checks_are_no_network(self) -> None:
        found = net_summary(scratch_facts(PURE_NET))
        self.assertEqual(dict.fromkeys(PURE_NET, ({}, 0)), loaded_effects(found))
        self.assertEqual([], effectful_functions(found))

    def test_a_socket_or_a_server_beside_an_address_check_is_network(self) -> None:
        found = net_summary(scratch_facts(IO_NET))
        self.assertEqual(dict.fromkeys(IO_NET, (1, 1)), network_counts(found))
        self.assertEqual(1, found["src/required.js"][1])

    def test_an_adapters_plain_constant_is_no_effect_and_its_functions_and_objects_are(self) -> None:
        self.assertEqual(["src/effect.js:call", "src/effect.js:member", "src/effect.js:object", "src/effect.js:passed"],
                         mixed_keys(scratch_facts(CONSTANTS), IO_RULES))

    def test_a_union_of_values_that_takes_a_boolean_is_no_optional_boolean(self) -> None:
        found = in_scratch(lambda work: facts_of(str(FACTS), work, UNIONS))
        assert isinstance(found, list)
        self.assertEqual({"src/flags.ts": 3, "src/values.ts": 0}, {f["path"]: f["optionalBooleans"] for f in found})

    def test_each_pure_twin_is_no_row_and_each_io_twin_is(self) -> None:
        self.assertEqual(CHOICES_EXPECTED, in_scratch(lambda work: choice_rows(str(FACTS), work)))

    def test_every_choice_mutant_changes_the_rows(self) -> None:
        names: List[str] = list(CHOICE_MUTANTS)
        with ThreadPoolExecutor(max_workers=3) as pool:
            found = dict(zip(names, pool.map(choice_mutant_rows, names)))
        self.assertEqual([], [n for n, rows in found.items() if rows == CHOICES_EXPECTED], "mutants the pairs do not catch")


if __name__ == "__main__":
    unittest.main()
