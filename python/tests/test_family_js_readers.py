"""What each reader of the family facts reads of a fixture, fact by fact, in both dialects, and the clone finder over them
(the family measure itself is in test_family_js.py). A node leg is skipped where node or npm are absent."""
from __future__ import annotations

import json
import os
import shutil
import unittest
from typing import Any, Dict, List, Mapping

from ratchets import family_js, family_js_run, js_tools
from test_family_js import FUNCTIONS_HEADER, PREDICATE, only, production, project

# ---- what each reader reads of a fixture, fact by fact ----

LOGIC_BODY = """  m(a: number, b: number) {
    if (a) {}
    let x = 0;
    x += 1;
    x = 2;
    const n = !a;
    for (const q of [a]) {}
    while (a) {}
    const t = a ? 1 : 2;
    const u = a + b;
    const v = a && b;
    try {} catch (e) {}
    switch (a) { case 1: break; }
    const w: string | undefined = undefined;
  }
"""
# the lines of LOGIC_BODY (1-based, from `class L {`): if, compound, plain =, !, for, while, ?:, +, &&, try and catch, switch and case
LOGIC_LINES_ESTREE = [3, 5, 7, 8, 9, 10, 11, 12, 13, 14]
LOGIC_LINES_TYPESCRIPT = [3, 5, 7, 8, 9, 10, 11, 12, 13, 14]


def read_facts(case: unittest.TestCase, dialect: str, sources: Mapping[str, str]) -> family_js_run.Facts:
    made = project(case, sources)
    node = family_js_run.Node(js_tools.Toolchain.here(), made.files, made.directory)
    return family_js_run.read_facts(node, family_js.DIALECTS[dialect], sorted(sources), made.directory)


def types_named(facts: Mapping[str, Mapping[str, Any]], path: str) -> Dict[str, Dict[str, Any]]:
    return {t["name"] or f"@{t['start']}": t for t in facts[path]["types"]}


@unittest.skipUnless(shutil.which("node") and shutil.which("npm"), "node and npm are needed to run the readers")
class EstreeReaderTest(unittest.TestCase):
    SOURCE = ("export interface Shape { width: number; }\n"
              "export interface Fetch {\n  fetch(url: string): string;\n  later: (x: number) => void;\n  size: number;\n}\n"
              "export abstract class Base {\n  abstract get(): string;\n}\n"
              "export class Impl extends Base implements Fetch {\n  held: Shape;\n  constructor(readonly inner: Fetch, other: Shape) { super(); }\n"
              "  fetch(url: string) { return url; }\n  get() { return ''; }\n  override toString() { return 'x'; }\n  later = (x: number) => x;\n}\n"
              "export const a: Fetch = { fetch: () => 1 };\n"
              "export const b = { fetch() { return 2; } } satisfies Fetch;\n"
              "export const c = { fetch: () => 3 } as Fetch;\n"
              "export function make(): Fetch {\n  return { fetch: () => 4 };\n}\n"
              "export const arrow = (): Fetch => ({ fetch: () => 5 });\n"
              "export const plain = { fetch: () => 6 };\n")

    def types(self) -> Dict[str, Dict[str, Any]]:
        return types_named(read_facts(self, "estree", {"src/a.ts": self.SOURCE}), "src/a.ts")

    def test_an_interface_is_an_abstraction_only_by_the_methods_it_declares(self) -> None:
        types = self.types()
        self.assertEqual((0, 2, 1), (types["Shape"]["abstractMembers"], types["Fetch"]["abstractMembers"], types["Base"]["abstractMembers"]))
        self.assertEqual((True, ["fetch", "later", "size"]), (types["Fetch"]["abstract"], types["Fetch"]["declared"]))

    def test_a_class_s_parents_wrapped_types_and_helpers_are_read_as_written_the_overrides_left_out(self) -> None:
        impl = self.types()["Impl"]
        self.assertEqual((["Base", "Fetch"], ["Fetch", "Shape", "Shape"]), (impl["written"], impl["wraps"]))
        self.assertEqual((["fetch", "get", "later"], 4), ([h["name"] for h in impl["helpers"]], impl["defs"] + 0))

    def test_an_object_literal_is_a_member_only_where_it_is_written_as_the_type(self) -> None:
        literals = [t for name, t in self.types().items() if name.startswith("@")]
        self.assertEqual(5, len(literals))
        self.assertEqual([["Fetch"]] * 5, [t["written"] for t in literals])

    def test_the_logic_lines_are_branches_loops_and_computations_and_a_type_annotation_is_none(self) -> None:
        facts = read_facts(self, "estree", {"src/l.ts": "class L {\n" + LOGIC_BODY + "}\n"})
        self.assertEqual(LOGIC_LINES_ESTREE, types_named(facts, "src/l.ts")["L"]["logicLines"])


@unittest.skipUnless(shutil.which("node") and shutil.which("npm"), "node and npm are needed to run the readers")
class TypeScriptReaderTest(unittest.TestCase):
    SOURCE = ("export interface Fetcher {\n  get(url: string): string;\n  size: number;\n}\n"
              "export type Closer = { close(): void };\n"
              "export type Both = Fetcher & { extra(): void };\n"
              "export abstract class Base {\n  abstract get(url: string): string;\n}\n"
              "export class Thrower {\n  get() {\n    throw new Error('x');\n  }\n}\n"
              "export class Impl extends Base implements Fetcher {\n  size = 1;\n  constructor(readonly inner: Fetcher, n: number) { super(); }\n"
              "  get(url: string) { return url; }\n  tick = () => 1;\n}\n"
              "export function make(inner: Fetcher): Fetcher {\n  return { get: (url) => inner.get(url), size: 1 };\n}\n"
              "export async function later(inner: Fetcher): Promise<Fetcher> {\n  return { get: (url) => url, size: 2 };\n}\n"
              "export const lit = { get: (url: string) => url, size: 3 } satisfies Fetcher;\n"
              "export const comma = (1, 2);\n")

    def types(self) -> Dict[str, Dict[str, Any]]:
        return types_named(read_facts(self, "typescript", {"src/a.ts": self.SOURCE}), "src/a.ts")

    def test_an_abstraction_is_an_interface_an_object_type_an_abstract_class_or_a_class_with_a_throw_only_method(self) -> None:
        types = self.types()
        abstract = {name: (t["abstract"], t["abstractMembers"]) for name, t in types.items() if not name.startswith("@")}
        self.assertEqual({"Fetcher": (True, 2), "Closer": (True, 1), "Both": (True, 1), "Base": (True, 1), "Thrower": (True, 1), "Impl": (False, 0)}, abstract)

    def test_ids_carry_the_scope_and_parents_and_wrapped_types_arrive_as_ids(self) -> None:
        types = self.types()
        self.assertEqual("src/a.ts:Fetcher", types["Fetcher"]["id"])
        self.assertEqual((["src/a.ts:Fetcher"], ["src/a.ts:Fetcher"]), (types["Both"]["parents"], types["Impl"]["wrapped"]))
        self.assertEqual(["src/a.ts:Base", "src/a.ts:Fetcher"], types["Impl"]["parents"])

    def test_an_object_literal_wraps_its_function_s_parameters_and_a_promise_of_the_type_is_the_type(self) -> None:
        literals = sorted((t for name, t in self.types().items() if name.startswith("@")), key=lambda t: t["start"])
        self.assertEqual([["Fetcher"], ["Fetcher"], ["Fetcher"]], [t["written"] for t in literals])
        self.assertEqual([["Fetcher"], ["Fetcher"], []], [t["wraps"] for t in literals])

    def test_the_logic_lines_are_branches_loops_and_computations_a_comma_and_a_plain_assignment_are_none(self) -> None:
        facts = read_facts(self, "typescript", {"src/l.ts": "class L {\n" + LOGIC_BODY + "}\n" + "export const comma = (1, 2);\n"})
        self.assertEqual(LOGIC_LINES_TYPESCRIPT, types_named(facts, "src/l.ts")["L"]["logicLines"])

    def test_a_name_resolves_to_the_one_of_that_name_else_the_one_in_its_file_else_the_one_it_imports(self) -> None:
        iface = "export interface Fetcher {\n  get(url: string): string;\n}\n"
        sources = {"src/a/fetch.ts": iface, "src/b/fetch.ts": iface, "src/b/sub/index.ts": iface,
                   "src/own.ts": iface + "class Own implements Fetcher {}\n",
                   "src/use.ts": "import { Fetcher } from './a/fetch';\nclass A implements Fetcher {}\n",
                   "src/pkg.ts": "import { Fetcher } from 'some-package';\nclass B implements Fetcher {}\n",
                   "src/dir.ts": "import { Fetcher } from './b/sub';\nclass C implements Fetcher {}\n",
                   "src/self.ts": "export interface Fetcher extends Fetcher {}\n"}
        facts = read_facts(self, "typescript", sources)
        parents = {path: types_named(facts, path) for path in ("src/own.ts", "src/use.ts", "src/pkg.ts", "src/dir.ts")}
        self.assertEqual(["src/own.ts:Fetcher"], parents["src/own.ts"]["Own"]["parents"])
        self.assertEqual(["src/a/fetch.ts:Fetcher"], parents["src/use.ts"]["A"]["parents"])
        self.assertEqual([], parents["src/pkg.ts"]["B"]["parents"])
        self.assertEqual(["src/b/sub/index.ts:Fetcher"], parents["src/dir.ts"]["C"]["parents"])
        self.assertEqual([], types_named(facts, "src/self.ts")["Fetcher"]["parents"])

    def test_a_wrapped_name_is_every_type_of_that_name(self) -> None:
        iface = "export interface Fetcher {\n  get(url: string): string;\n}\n"
        facts = read_facts(self, "typescript", {"src/a.ts": iface, "src/b.ts": iface,
                                               "src/w.ts": "class W { constructor(readonly inner: Fetcher) {} }\n"})
        self.assertEqual(["src/a.ts:Fetcher", "src/b.ts:Fetcher"], types_named(facts, "src/w.ts")["W"]["wrapped"])

    def test_two_declarations_of_one_name_in_a_file_are_ambiguous_not_the_first(self) -> None:
        source = ("export interface Fetcher {\n  get(): string;\n}\nfunction scope() {\n  interface Fetcher {\n    other(): string;\n  }\n}\n"
                  "class X implements Fetcher {}\n")
        facts = read_facts(self, "typescript", {"src/a.ts": source, "src/b.ts": "export interface Fetcher {\n  get(): string;\n}\n"})
        self.assertEqual([], types_named(facts, "src/a.ts")["X"]["parents"])

    def test_the_tokens_of_a_file_holding_types_are_read_and_those_of_a_file_holding_none_are_not(self) -> None:
        facts = read_facts(self, "typescript", {"src/a.ts": "export interface Fetcher {\n  get(): string;\n}\n", "src/b.ts": "export const x = 1;\n"})
        self.assertEqual((True, []), (len(facts["src/a.ts"]["tokens"]) > 5, facts["src/b.ts"]["tokens"]))

    def test_clones_counted_over_tokens_find_the_clone_jscpd_finds_in_a_simple_family(self) -> None:
        made = project(self, {"src/fetch.ts": production(["A", "B", "C", "D"], PREDICATE), "areas.tsv": "app\tproduction\tsrc\n"})
        args = ["--dialect", "typescript", "--areas", "areas.tsv", "--functions-tsv", "functions.tsv"]
        made.files.write_text("functions.tsv", FUNCTIONS_HEADER)
        found = {how: only(made.measure([*args, "--clones", how])) for how in ("tokens", "jscpd")}
        self.assertEqual({"tokens": 1, "jscpd": 1}, {how: len(h.clones) for how, h in found.items()})


@unittest.skipUnless(shutil.which("node") and shutil.which("npm"), "node and npm are needed to run the readers")
class CloneFinderTest(unittest.TestCase):
    LINE = "export const total = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12]\n  .map((x) => x * 2)\n  .filter((x) => x > 4);\n"

    def groups(self, spans: List[Dict[str, Any]], sources: Mapping[str, str]) -> List[Any]:
        made = project(self, sources)
        node = family_js_run.Node(js_tools.Toolchain.here(), made.files, made.directory)
        made.files.write_text("spans.json", json.dumps(spans))
        return list(node.run("family_clones.js", ["--root", made.directory, "--spans", "spans.json"], os.path.join(made.directory, "out.json")))

    def test_a_span_is_compared_from_its_first_line_to_its_last_and_no_further(self) -> None:
        spans = [{"file": "a.ts", "start": 1, "end": 3}, {"file": "b.ts", "start": 1, "end": 3}]
        found = self.groups(spans, {"a.ts": self.LINE + "const other = 1;\n", "b.ts": self.LINE})
        self.assertEqual([[(0, 1, 3), (1, 1, 3)]], [[(c["index"], c["start"], c["end"]) for c in g["copies"]] for g in found])
        outside = [{"file": "a.ts", "start": 2, "end": 3}, {"file": "b.ts", "start": 2, "end": 3}]
        self.assertEqual([], self.groups(outside, {"a.ts": self.LINE + "const other = 1;\n", "b.ts": self.LINE + "const another = 2;\n"}))

    def test_a_svelte_file_is_compared_as_its_script_blocks(self) -> None:
        component = "<script>\n" + self.LINE + "</script>\n<p>markup</p>\n"
        spans = [{"file": "a.svelte", "start": 2, "end": 4}, {"file": "b.ts", "start": 1, "end": 3}]
        self.assertEqual(1, len(self.groups(spans, {"a.svelte": component, "b.ts": self.LINE})))


if __name__ == "__main__":
    unittest.main()
