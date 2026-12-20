"""The JS/TS report's measures, run for real under node (movies' js_quality_report_test.py, ported when its copies of node/js-quality
were deleted): the coupling and clone-grouping modules alone, then the whole report over a fixture checkout with the pinned tools
(installed once per lock into the tool cache) -- every measure's over-limit row is found (cognitive and cyclomatic complexity, inner
defs, function and file length, a clone group, a module cycle, a directory cycle), what must not count does not (callbacks as inner
defs, two files importing alike as a clone, a decorative comment rule as a clone), the classic-script globals graph resolves
`/* global */` names to their `/* exported */` files, and a file no measure can read refuses the run."""
from __future__ import annotations

import json
import os
import pathlib
import re
import shutil
import subprocess
import tempfile
import unittest
from typing import Dict, List, Tuple

from ratchets import tool_process
from ratchets.js_tools import Toolchain
from scratch_git import commit_all, scratch_repo

NODE = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "node", "js-quality")
LIMITS = {"cognitive": 10, "cyclomatic": 10, "innerDefs": 2, "lines": 50, "fileLines": 500, "fanOut": 9, "distance": 0.2,
          "distanceMinModules": 8}
NODE_LOGIC = r'''
const { cycles, globalEdges, measureCoupling } = require("./coupling");
const { groupPairs } = require("./clones");
const edges = new Map([["a", new Set(["b"])], ["b", new Set(["a"])], ["c", new Set(["a"])]]);
console.log("cycles " + JSON.stringify(cycles(["a", "b", "c"], edges)));
const texts = new Map([
  ["s/x.js", "/* global bar */\n/* exported foo */\nfunction foo() {}\n"],
  ["s/y.js", "/* global foo, PAGE_CONST */  // x.js\n/* exported bar,\n   baz */\n"],
  ["p/t.js", "/* global baz, foo:writable */\n"],
]);
const g = globalEdges([...texts.keys()], [...texts.keys()], texts);
console.log("globals " + [...g.edges].map(([f, s]) => f + ">" + [...s].join("+")).join(" ") + " templates " + g.templateNames.get("s/y.js"));
const m = measureCoupling(g.edges, texts, g.templateNames);
console.log("module cycles " + JSON.stringify(m.moduleCycles) + " dirs " + m.packages.map((p) => p.dir + ":" + p.ca + "/" + p.ce).join(" "));
const pairs = [{ tokens: 60, copies: [{ file: "a", start: 1, end: 9 }, { file: "b", start: 3, end: 11 }] },
               { tokens: 70, copies: [{ file: "b", start: 3, end: 11 }, { file: "c", start: 5, end: 13 }] }];
console.log("groups " + JSON.stringify(groupPairs(pairs).map((group) => [group.tokens, group.copies.map((copy) => copy.file).join("")])));
'''
CLONED = """export function render(items) {
  const rows = [];
  for (const item of items) {
    const cell = { id: item.id, name: item.name, value: item.value * 2, label: `${item.name}: ${item.value}` };
    rows.push(cell);
  }
  return rows.filter((row) => row.value > 10).map((row) => row.label).join(", ");
}"""
RULE = "// ───── a section heading ─────\n" * 60


def branchy(name: str) -> str:
    """A function of six `if`s each holding one: cognitive 6 x (1 + 2) = 18, cyclomatic 13."""
    body = "".join(f"  if (a > {i}) {{ if (b > {i}) {{ a += 1; }} }}\n" for i in range(1, 7))
    return f"export function {name}(a, b) {{\n{body}  return a;\n}}\n"


def fixture_files() -> Dict[str, str]:
    imports = "".join(f"import {{ name{i}, other{i} }} from './module-{i}.js';\n" for i in range(1, 13))
    core = ("import { helper } from '../feature/f.js';\n" + branchy("complicated")
            + "export function holder(list) {\n  function one() { return 1; }\n  const two = () => 2;\n"
            + "  const three = function () { return 3; };\n"
            + "  list.forEach((x) => x); list.map(function (y) { return y; });\n"
            + "  return one() + two() + three() + helper();\n}\n"
            + "export function long() {\n" + "".join(f"  let v{i} = {i};\n" for i in range(1, 56)) + "}\n")
    twins = "".join(f"export function {outer}() {{\n  function twin() {{\n"
                    + "".join(f"    // {outer} {i}\n" for i in range(1, 56)) + "  }\n  return twin;\n}\n"
                    for outer in ("one", "two"))
    files = {
        "app/core/c.js": core,
        "app/feature/f.js": "import { complicated } from '../core/c.js';\nexport function helper() { return complicated(1, 2); }\n",
        "app/core/big.js": "".join(f"// line {i}\n" for i in range(1, 601)),
        "app/core/clone-a.js": imports + CLONED + "\n",
        "app/feature/imports-only-a.js": imports + "export const x = 1;\n",
        "app/feature/imports-only-b.js": imports + "export const y = 2;\n",
        "app/feature/clone-b.js": CLONED + "\n",
        "app/types/shape.ts": "export interface Shape { side: number }\nexport type Id = string;\n",
        # body-less TypeScript functions (an overload signature, an abstract method): facts.js read them as a crash once
        "app/ts/abstract.ts": "export abstract class Base { abstract run(a: number): void; }\n"
                              "export function f(a: string): string;\nexport function f(a: number): number;\n"
                              "export function f(a: any): any { return a; }\n",
        "hub/hub.mjs": "".join(f"import {{ leaf{i} }} from './leaf{i}.mjs';\n" for i in range(1, 11)) + "export const all = [leaf1];\n",
        "app/feature/twins.js": twins,
        # a decorative rule written alike in two files, around code that differs: comments are no clone tokens
        "app/core/rule-a.js": RULE + "export const ruleA = 1;\n",
        "app/feature/rule-b.js": RULE + "export const ruleB = 2;\n",
        "web/shared/a.js": "/* global second */  // b.js\n/* exported first */\nfunction first() { return second(); }\n",
        "web/shared/b.js": "/* global first, FROM_TEMPLATE */\n/* exported second */\nfunction second() { return first() + FROM_TEMPLATE; }\n",
    }
    files.update({f"hub/leaf{i}.mjs": f"export const leaf{i} = {i};\n" for i in range(1, 11)})
    return files


class Report:
    """One report run: the node status, its stderr, the files it wrote (by name) and the over-limit rows."""

    def __init__(self, code: int, said: str, written: Dict[str, str]) -> None:
        self.code, self.said, self.written = code, said, written

    def row(self, kind: str) -> str:
        rows = [line.split("\t")[1:3] for line in self.written["over-limit.tsv"].splitlines() if line.startswith(kind + "\t")]
        return "".join(f"{key}\t{value};" for key, value in sorted(rows))


def run_report(work: str, files: Dict[str, str], areas: List[str]) -> Report:
    toolchain = Toolchain.here()
    repo = scratch_repo(os.path.join(work, "repo"))
    for name, text in files.items():
        os.makedirs(os.path.dirname(os.path.join(repo, name)), exist_ok=True)
        pathlib.Path(repo, name).write_text(text, encoding="utf-8")
    commit_all(repo, "files")
    limits_file, out = os.path.join(work, "limits.json"), os.path.join(work, "out")
    pathlib.Path(limits_file).write_text(json.dumps(LIMITS), encoding="utf-8")
    argv = ["node", toolchain.report_script(), "--root", repo, "--out", out, "--limits", limits_file,
            *[word for area in areas for word in ("--area", area)]]
    done = toolchain.runner.capture(tool_process.Command(argv, toolchain.node_env(toolchain.ensure()), cwd=repo))
    written = {name: pathlib.Path(out, name).read_text(encoding="utf-8") for name in os.listdir(out)} if os.path.isdir(out) else {}
    return Report(done.code, done.stderr, written)


@unittest.skipIf(shutil.which("node") is None, "node is not installed")
class CouplingLogicTest(unittest.TestCase):
    """report.js's coupling and clone-grouping modules, node alone."""

    def test_cycles_globals_directories_and_clone_groups(self) -> None:
        done = subprocess.run(["node", "-e", NODE_LOGIC], cwd=NODE, capture_output=True, text=True, timeout=120, check=False)
        self.assertEqual(0, done.returncode, done.stderr)
        self.assertEqual([
            'cycles [["a","b"]]',  # a cycle is its strongly connected component, a node outside it none
            # /* global */ names resolve to the /* exported */ (or top-level function) file; others are template globals
            "globals s/x.js>s/y.js s/y.js>s/x.js p/t.js>s/y.js+s/x.js templates 1",
            'module cycles [["s/x.js","s/y.js"]] dirs s:1/0 p:0/2',  # ...and form a module cycle; each directory's Ca/Ce
            'groups [[70,"abc"]]',  # pairs sharing a copy are one clone group, at its largest token count
        ], done.stdout.splitlines())


@unittest.skipUnless(shutil.which("node") and shutil.which("npm"), "node and npm are needed to run the report")
class EndToEndTest(unittest.TestCase):
    """The whole report over a fixture checkout, with the pinned tools."""

    def setUp(self) -> None:
        self.work = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.work, True)

    def run_fixture(self, extra: Dict[str, str] = {}, areas: Tuple[str, ...] = ("app=app", "web:globals=web", "hub=hub")) -> Report:
        return run_report(self.work, {**fixture_files(), **extra}, list(areas))

    def test_every_measure_s_over_limit_row(self) -> None:
        report = self.run_fixture()
        self.assertEqual(0, report.code, report.said)
        self.assertEqual("app/core/c.js:complicated\t18;", report.row("cognitive"))
        self.assertEqual("app/core/c.js:complicated\t13;", report.row("cyclomatic"))
        self.assertEqual("app/core/c.js:holder\t3;", report.row("inner-defs"))  # the three named ones, not the callbacks
        # a function over 50 lines, keyed by file and name (no line: an edit above never re-keys it), a later same-named one #2
        self.assertEqual("app/core/c.js:long\t57;app/feature/twins.js:twin\t57;app/feature/twins.js:twin#2\t57;",
                         re.sub(r"app.feature.twins.js:(one|two)\t[0-9]+;", "", report.row("method-lines")))
        self.assertEqual("clone-tokens\t50;cognitive\t10;copies\t0;cycle\t0;cyclomatic\t10;file-lines\t500;inner-defs\t2;method-lines\t50;",
                         report.row("limit"))  # each limit a row
        self.assertEqual("app/core/big.js\t600;", report.row("file-lines"))
        # the one clone group (its files joined by |, its copies), the files importing alike none, the comment rule none
        self.assertEqual("app/core/clone-a.js|app/feature/clone-b.js\t2;", report.row("copies"))
        # the module cycles (imports and globals) and the directory cycle
        self.assertEqual("app/core/c.js|app/feature/f.js\t2;app/core|app/feature\t2;web/shared/a.js|web/shared/b.js\t2;", report.row("cycle"))
        coupling = report.written["coupling.tsv"].splitlines()
        # the globals graph counts a template-only name apart
        self.assertEqual(["module\tweb\tweb/shared/b.js\tfan-out=1 template-globals=1"], [line for line in coupling if "web/shared/b.js" in line])
        # a type-only TypeScript module is abstract (A = 1 in its directory)
        [types] = [line for line in coupling if "directory\tapp\tapp/types" in line]
        self.assertEqual(["A=1.00"], re.findall(r"A=[0-9.]*", types))

    def test_a_typescript_file_with_bodyless_functions_is_read_by_every_measure(self) -> None:
        report = self.run_fixture(areas=("app=app",))
        self.assertEqual(0, report.code, report.said)
        self.assertNotIn("not read", report.said)
        self.assertIn("app/ts/abstract.ts", [module["path"] for module in json.loads(report.written["modules.json"])])

    def test_a_file_a_measure_cannot_read_refuses_the_run_instead_of_being_left_out(self) -> None:
        report = self.run_fixture({"app/broken.js": "export function (((\n"}, areas=("app=app",))
        self.assertEqual(2, report.code, report.said)
        self.assertIn("app/broken.js", report.said)

    def test_an_area_of_a_bad_shape_is_refused(self) -> None:
        report = self.run_fixture(areas=("bad shape",))
        self.assertEqual(2, report.code, report.said)


if __name__ == "__main__":
    unittest.main()
