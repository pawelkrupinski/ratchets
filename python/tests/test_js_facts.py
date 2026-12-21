"""THE JS EXTRACTOR (node/js-quality/facts.js) run under node over a fixture, and proved by mutation: movies' JsFactsTest and the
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
from typing import Dict, List, Tuple

from ratchets.js_tools import Toolchain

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
    "ref": ({}, ["src/lib.js"], [], [], 1, 0),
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
    "js optional boolean not read": ("if (kinds.includes('TSBooleanKeyword') && kinds.some((k) => absent.has(k))) count += 1;", ";"),
    "js imported calls not read": ("if (imported) here.importCalls.add(imported);", ";"),
    "a shadowed global is an adapter's": (" && !scopes.some((s) => s.has(name));", ";"),
    "a js arm's computation is straight": ("return rule ? rule(e) : false;", "return rule ? rule(e) : true;"),
    "js function effects not read": ("if (effect) here.effects[effect] = (here.effects[effect] || 0) + 1;", ";"),
    "js adapter calls not read": ("if (bound && bound.module) here.calls.add(bound.module);", ";"),
    "js decisions not counted": ("here.cyclomatic += decisionsAt(node);", ";"),
    "js references not read": ("if (reference) found.add(JSON.stringify(reference));", ";"),
}


def read_facts(facts_js: str, work: str) -> Dict[str, object]:
    """What `facts_js` reads from FIXTURE's page.ts: the summary EXPECTED has the shape of (a crash raises)."""
    toolchain = Toolchain.here()
    driver = os.path.join(work, "driver.js")
    with open(driver, "w", encoding="utf-8") as handle:
        handle.write(DRIVER)
    done = subprocess.run(["node", driver, facts_js, json.dumps(FIXTURE)], env=dict(toolchain.node_env(toolchain.ensure())),
                          capture_output=True, text=True, timeout=120)
    if done.returncode != 0:
        raise AssertionError(f"facts.js did not run: {done.stderr}")
    measured = json.loads(done.stdout)
    assert not measured["unparsed"], measured["unparsed"]
    page = next(f for f in measured["facts"] if f["path"] == "src/page.ts")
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


def mutant_reads(name: str) -> object:
    old, new = MUTANTS[name]
    with tempfile.TemporaryDirectory() as work:
        scratch = os.path.join(work, "js-quality")
        shutil.copytree(FACTS.parent, scratch, ignore=shutil.ignore_patterns("node_modules"))
        mutated(scratch, old, new)
        try:
            return normal(read_facts(os.path.join(scratch, "facts.js"), work))
        except AssertionError as crash:
            return f"crashed: {crash}"


@unittest.skipUnless(shutil.which("node") and shutil.which("npm"), "node and npm are needed to run facts.js")
class JsFactsTest(unittest.TestCase):
    def test_the_extractor_reads_state_effects_calls_decisions_references_and_optional_booleans(self) -> None:
        with tempfile.TemporaryDirectory() as work:
            self.assertEqual(normal(EXPECTED), normal(read_facts(str(FACTS), work)))

    def test_every_mutant_of_the_extractor_changes_what_it_reads(self) -> None:
        names: List[str] = list(MUTANTS)
        with ThreadPoolExecutor(max_workers=3) as pool:
            reads = dict(zip(names, pool.map(mutant_reads, names)))
        survivors = [name for name, read in reads.items() if read == normal(EXPECTED)]
        self.assertEqual([], survivors, "mutants the fixture does not catch")


if __name__ == "__main__":
    unittest.main()
