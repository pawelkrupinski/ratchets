"""The family measure over JS/TS/Svelte (family_js.py, family_js_run.py, node/js-quality/family_facts.js and its readers), in
both dialects: the cases of the estree consumer's families_test.py (its JS leg) and of the typescript consumer's families.test.mjs, run under node over
fixture files, plus the pure steps over the facts' own shape. A node leg is skipped where node or npm are absent, as
test_js_facts.py's is."""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
from typing import Any, Dict, List, Mapping, Sequence

from ratchets import families, family_js, family_js_run, family_rows, js_tools
from ratchets.seams.tool_files import Files, LocalDisk

NODE = bool(shutil.which("node") and shutil.which("npm"))
LIMITS = {"cognitive": 10.0, "cyclomatic": 10.0, "method-lines": 50.0}


class Listing:
    """What `git ls-files` lists: the paths given, narrowed to those under the paths asked."""

    def __init__(self, paths: Sequence[str]) -> None:
        self.paths = list(paths)

    def lines(self, *args: str) -> List[str]:
        under = args[2:]
        return [p for p in self.paths if not under or any(p.startswith(u) for u in under)]


def only(healths: Sequence[families.Health]) -> families.Health:
    assert len(healths) == 1, [h.family.root.id for h in healths]
    return healths[0]


def counts(h: families.Health) -> Dict[str, int]:
    return dict(h.components())


def measured_only(healths: Sequence[families.Health]) -> List[families.Health]:
    return [h for h in healths if families.measured(h, families.Limits())]


class Project:
    """Files written under a scratch directory, measured by family_js_run as a consumer's run would."""

    def __init__(self, files: Mapping[str, str]) -> None:
        self.directory = tempfile.mkdtemp(prefix="family-js-test-")
        for relative, text in files.items():
            os.makedirs(os.path.dirname(os.path.join(self.directory, relative)), exist_ok=True)
            with open(os.path.join(self.directory, relative), "w", encoding="utf-8") as handle:
                handle.write(text)
        self.paths = sorted(files)
        self.files = Files(LocalDisk(), self.directory)

    def measure(self, argv: Sequence[str]) -> List[families.Health]:
        args = family_js_run.parse(["--root", self.directory, "--floor", "1", *argv])
        node = family_js_run.Node(js_tools.Toolchain.here(), self.files, self.directory)
        with self.files.scratch("family-js-test-") as where:
            return family_js_run.measure(node, args, self.files, Listing(self.paths), where)

    def close(self) -> None:
        shutil.rmtree(self.directory, ignore_errors=True)


def project(case: unittest.TestCase, files: Mapping[str, str]) -> Project:
    made = Project(files)
    case.addCleanup(made.close)
    return made


# ---- the facts' own shape (the estree consumer's reader), no node ----

def fact(name: str, start: int, end: int, written: List[str], body: List[str], logic: List[int], abstract: bool = False) -> Dict[str, Any]:
    helpers = [] if abstract else [{"name": "isOverload", "line": start + 1, "end": end - 1, "tokens": body}]
    return {"name": name, "abstract": abstract, "written": written, "abstractMembers": 1 if abstract else 0, "declared": ["fetch"],
            "helpers": helpers, "defs": 1 + len(helpers), "logicLines": logic, "wraps": [], "start": start, "end": end}


BODY = ("if ( status === 429 || status === 503 ) { return true ; } if ( body . length > 4096 ) { return false ; } "
        "return body . toLowerCase ( ) . includes ( 'rate limit' ) && ! body . startsWith ( '<' ) ;").split()


class FamilyJsFactsTest(unittest.TestCase):
    def read(self) -> Dict[str, Dict[str, Any]]:
        lines = [(t, 3) for t in BODY]
        return {"src/port.ts": {"types": [fact("Fetch", 1, 3, [], [], [], abstract=True)], "tokens": []},
                "src/impls.ts": {"types": [fact(f"Impl{n}", 10 * n + 1, 10 * n + 9, ["Fetch"], BODY, [10 * n + 3]) for n in range(5)],
                                 "tokens": [(t, 10 * n + 3) for n in range(5) for t, _ in lines]},
                "test/fakes.ts": {"types": [fact("FakeFetch", 1, 9, ["Fetch"], BODY, [3])], "tokens": lines}}

    def measure(self, dialect: family_js.Dialect, functions: family_js.Functions) -> families.Health:
        read = self.read()
        types = family_js.with_over_limit(family_js.types_of(read, frozenset({"src/port.ts", "src/impls.ts"}), dialect), functions, LIMITS, dialect)
        return only(family_js.measure(types, read, dialect))

    def test_members_resolve_by_name_and_a_test_member_copying_logic_is_drift(self) -> None:
        slow = {"src/impls.ts": [(3, "Impl0.isOverload", {"cognitive": 12.0, "cyclomatic": 3.0, "method-lines": 4.0})]}
        h = self.measure(family_js.ESTREE, slow)
        self.assertEqual(("src/port.ts:Fetch", 6), (h.family.root.id, h.members))
        self.assertEqual((1, 1, 2, 1), (len(h.clones), len(h.concepts), len(h.drifting), len(h.over_limit)))
        self.assertGreater(h.score(), 20)

    def test_a_function_belongs_to_a_type_from_its_first_line_in_estree_and_from_the_next_in_the_typescript(self) -> None:
        first = {"src/impls.ts": [(1, "head", {"cognitive": 0.0, "cyclomatic": 0.0, "method-lines": 60.0})]}
        self.assertEqual(1, len(self.measure(family_js.ESTREE, first).over_limit))
        read = self.read()
        types = family_js.types_of(read, frozenset({"src/port.ts", "src/impls.ts"}), family_js.ESTREE)
        typescript = family_js.with_over_limit(types, first, LIMITS, family_js.TYPESCRIPT)
        self.assertEqual([], [o for t in typescript for o in t.over_limit])

    def test_a_function_on_the_last_line_of_a_type_belongs_to_it_and_one_past_it_does_not(self) -> None:
        def rows(line: int) -> family_js.Functions:
            return {"src/impls.ts": [(line, "f", {"cognitive": 0.0, "cyclomatic": 0.0, "method-lines": 60.0})]}
        self.assertEqual(1, len(self.measure(family_js.ESTREE, rows(9)).over_limit))
        self.assertEqual(0, len(self.measure(family_js.ESTREE, rows(10)).over_limit))

    def test_an_abstraction_is_never_over_limit(self) -> None:
        rows = {"src/port.ts": [(2, "f", {"cognitive": 0.0, "cyclomatic": 0.0, "method-lines": 60.0})]}
        types = family_js.types_of(self.read(), frozenset({"src/port.ts"}), family_js.ESTREE)
        measured = family_js.with_over_limit(types, rows, LIMITS, family_js.ESTREE)
        self.assertEqual([], [t.id for t in measured if t.over_limit])

    def test_the_functions_of_a_test_member_s_file_are_measured_in_the_typescript_only(self) -> None:
        read = self.read()
        types = family_js.types_of(read, frozenset({"src/port.ts", "src/impls.ts"}), family_js.ESTREE)
        for dialect, expected in ((family_js.ESTREE, ["src/impls.ts"]), (family_js.TYPESCRIPT, ["src/impls.ts", "test/fakes.ts"])):
            self.assertEqual(expected, family_js.member_files(types, dialect), dialect.name)

    def test_two_types_of_one_id_keep_apart_and_a_function_measure_is_read_from_a_tsv_and_from_rows(self) -> None:
        twice = [family_js.type_of("a.ts", fact("Same", 1, 2, [], [], []), True, family_js.ESTREE)] * 2
        self.assertEqual(["a.ts:Same", "a.ts:Same#2"], [t.id for t in family_js.unique_ids(twice)])
        tsv = "file\tline\tname\tarea\tcognitive\tcyclomatic\tinner-defs\tlines\nsrc/a.js\t4\tf\tweb\t11\t3\t0\t60\nshort\n"
        self.assertEqual({"src/a.js": [(4, "f", {"cognitive": 11.0, "cyclomatic": 3.0, "method-lines": 60.0})]}, family_js.functions_of_tsv(tsv))
        rows = [{"file": "x.ts", "line": 2, "name": "g", "cognitive": 1, "cyclomatic": 2, "lines": 3}]
        self.assertEqual({"x.ts": [(2, "g", {"cognitive": 1.0, "cyclomatic": 2.0, "method-lines": 3.0})]}, family_js.functions_of_rows(rows))

    def test_a_dialect_that_resolves_in_its_reader_takes_the_ids_it_gives(self) -> None:
        read = {"a.ts": {"types": [{**fact("Impl", 1, 5, ["Fetch"], [], []), "id": "a.ts:Scope.Impl", "parents": ["a.ts:Other"], "wrapped": ["a.ts:W"]}],
                         "tokens": []}}
        [only_type] = family_js.types_of(read, frozenset(), family_js.TYPESCRIPT)
        self.assertEqual(("a.ts:Scope.Impl", ("a.ts:Other",), ("a.ts:W",)), (only_type.id, only_type.parents, only_type.wrapped))


# ---- which sources, which are production (no node) ----

AREAS = ("# areas\nshell\tproduction\tapp/src !*.test.*\nlib\tproduction\tlib\nunit\treport\tapp/src lib\nalias\t@x\tlib\n")


class SourcesTest(unittest.TestCase):
    def test_the_first_area_holding_a_file_decides_and_a_glob_exclusion_passes_it_to_the_next(self) -> None:
        paths = ["app/src/a.ts", "app/src/a.test.ts", "lib/b.js", "tools/c.js"]
        self.assertEqual({"app/src/a.ts", "lib/b.js"}, family_js_run.production_of(AREAS, paths))

    def test_a_source_no_area_holds_is_not_read(self) -> None:
        paths = ["app/src/a.ts", ".yarn/releases/yarn.cjs", "lib/b.js", "tools/c.js"]
        self.assertEqual(["app/src/a.ts", "lib/b.js"], family_js_run.held_by_an_area(AREAS, paths))

    def test_a_report_area_listed_first_keeps_a_file_out_of_a_later_production_one(self) -> None:
        areas = "unit\treport\tapp/src/x\nshell\tproduction\tapp\n"
        self.assertEqual({"app/y.ts"}, family_js_run.production_of(areas, ["app/y.ts", "app/src/x/a.ts"]))

    def test_an_areas_file_with_no_production_area_could_not_be_measured(self) -> None:
        with self.assertRaises(family_js_run.CouldNotMeasure):
            family_js_run.production_of("unit\treport\tapp\n", ["app/a.ts"])

    def test_fewer_sources_than_the_floor_could_not_be_measured(self) -> None:
        made = project(self, {"a.ts": "export const a = 1;\n", "areas.tsv": "app\tproduction\t.\n"})
        with self.assertRaises(family_js_run.CouldNotMeasure):
            made.measure(["--dialect", "typescript", "--areas", "areas.tsv", "--floor", "5"])

    def test_a_node_script_that_fails_could_not_be_measured(self) -> None:
        class Failing:
            def ensure(self) -> str:
                return "installed"

            def script(self, name: str) -> str:
                return name

            def run_script(self, installed: str, script: str, arguments: Sequence[str], cwd: str) -> int:
                return 3
        with tempfile.TemporaryDirectory() as directory:
            node = family_js_run.Node(Failing(), Files(LocalDisk(), directory), directory)  # type: ignore[arg-type]
            with self.assertRaises(family_js_run.CouldNotMeasure):
                node.run("family_facts.js", [], os.path.join(directory, "out.json"))

    def test_only_sources_that_are_not_dependencies_bundles_or_declarations_are_read(self) -> None:
        for path, read in {"a.ts": True, "b.svelte": True, "c.mjs": True, "d.min.js": False, "node_modules/e.js": False, "f.d.ts": False,
                           "g/dist/h.js": False, "i.py": False}.items():
            self.assertEqual(read, family_js_run.is_source(path), path)

    def test_estree_sources_are_the_production_list_and_the_tracked_sources_under_the_test_roots(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            files = Files(LocalDisk(), directory)
            files.write_text("prod.txt", "src/a.js\nsrc/b.js\n")
            for path in ("src/a.js", "src/b.js", "tests/t.ts", "tests/readme.md", "elsewhere/x.js"):
                files.write_text(path, "")
            args = family_js_run.parse(["--root", directory, "--dialect", "estree", "--production-files", "prod.txt", "--test-root", "tests"])
            listing = Listing(["src/a.js", "tests/t.ts", "tests/readme.md", "elsewhere/x.js"])
            self.assertEqual((["src/a.js", "src/b.js", "tests/t.ts"], {"src/a.js", "src/b.js"}), family_js_run.sources_of(args, files, listing))


# ---- the estree reader over TS fixtures ----

TS_PORT = "export interface Fetch {\n  fetch(url: string): string;\n}\nexport interface Shape {\n  width: number;\n}\n"
TS_OVERLOAD = ("  isOverload(status: number, body: string): boolean {\n    if (status === 429 || status === 503) {\n"
               "      return true;\n    }\n    return body.toLowerCase().includes('rate limit') && body.length < 4096 && !body.startsWith('<');\n  }\n")
ESTREE_ARGS = ["--dialect", "estree", "--production-files", "production.txt", "--test-root", "test", "--functions-tsv", "functions.tsv"]


def classes(overload: str) -> str:
    bodies = ["url", "url.toUpperCase()", "url ? url : ''", "String(url.length * 2)", "url.trim()"]
    return "import { Fetch } from './port';\n" + "".join(
        f"export class Impl{n} implements Fetch {{\n  fetch(url: string): string {{\n    return {b};\n  }}\n{overload}}}\n" for n, b in enumerate(bodies))


@unittest.skipUnless(NODE, "node and npm are needed to run the readers")
class EstreeFamiliesTest(unittest.TestCase):
    def facts(self, sources: Mapping[str, str]) -> List[families.Health]:
        production = "".join(f"{p}\n" for p in sources if p.startswith("src/"))
        header = "file\tline\tname\tarea\tcognitive\tcyclomatic\tinner-defs\tlines\n"
        return project(self, {**sources, "production.txt": production, "functions.tsv": header}).measure(ESTREE_ARGS)

    def test_a_clean_ts_family_scores_low_and_a_messy_one_high(self) -> None:
        literal = "import { Fetch } from '../src/port';\nexport const canned: Fetch = { fetch: (url: string) => 'ok' };\n"
        clean = only(self.facts({"src/port.ts": TS_PORT, "src/impls.ts": classes(""), "test/canned.ts": literal}))
        self.assertEqual((6, 5, 0), (clean.members, clean.judged, clean.score()))  # the typed literal a member, scenario data
        fake = ("import { Fetch } from '../src/port';\nexport class FakeFetch implements Fetch {\n"
                "  fetch(url: string): string {\n    return url ? 'fake' : '';\n  }\n" + TS_OVERLOAD + "}\n")
        messy = only(self.facts({"src/port.ts": TS_PORT, "src/impls.ts": classes(TS_OVERLOAD), "test/fakes.ts": fake}))
        self.assertEqual((1, 1, 2), (len(messy.clones), len(messy.concepts), len(messy.drifting)))
        self.assertEqual(100, messy.score())

    def test_a_clone_between_members_of_two_families_counts_in_both_in_estree(self) -> None:
        closer = "export interface Closer {\n  close(): void;\n}\n"
        both = "".join(f"export class B{n} implements Fetch, Closer {{\n  fetch(url: string) {{ return url; }}\n  close() {{}}\n{TS_OVERLOAD}}}\n" for n in range(2))
        alone = "".join(f"export class C{n} implements Fetch {{\n  fetch(url: string) {{ return '{n}'; }}\n}}\n" for n in range(3))
        closing = "".join(f"export class D{n} implements Closer {{\n  close() {{ return {n}; }}\n}}\n" for n in range(3))
        found = measured_only(self.facts({"src/port.ts": TS_PORT + closer, "src/impls.ts": "import { Fetch, Closer } from './port';\n" + both + alone + closing}))
        self.assertEqual([1, 1], sorted(len(h.clones) for h in found))

    def test_a_file_that_does_not_parse_is_left_out_not_fatal(self) -> None:
        found = self.facts({"src/port.ts": TS_PORT, "src/impls.ts": classes(""), "src/broken.ts": "export class {{{ \n"})
        self.assertEqual(5, only(found).members)


# ---- the typescript reader, the cases of families.test.mjs ----

ROOT = "src/fetch.ts:Fetcher"
FETCHER = "export interface Fetcher {\n  get(url: string): string;\n}\n"
PREDICATE = ('\n  isOverload(code: number, body: string): boolean {\n    if (code === 429 || code === 503) return true;\n'
             '    return body.toLowerCase().includes("rate limit") && body.length < 400 && !body.startsWith("<html");\n  }\n')


def member(name: str, body: str = "", parent: str = "implements Fetcher") -> str:
    return f'\nexport class {name} {parent} {{\n  get(url: string): string {{\n    return url + "/{name}";\n  }}\n{body}}}\n'


def stub(name: str) -> str:
    return f'\nconst {name}: Fetcher = {{ get: () => "canned" }};\n'


def production(names: Sequence[str], body: str = "") -> str:
    return FETCHER + "".join(member(n, body) for n in names)


LETTERS = ["A", "B", "C", "D", "E"]
CLOSER = "export interface Closer {\n  close(): void;\n}\n"
PACED = "export interface Paced extends Fetcher {\n  pace(): number;\n}\n"
FUNCTIONS_HEADER = "file\tline\tname\tarea\tcognitive\tcyclomatic\tinner-defs\tlines\n"


@unittest.skipUnless(NODE, "node and npm are needed to run the readers")
class TypeScriptFamiliesTest(unittest.TestCase):
    def all_families(self, files: Mapping[str, str], functions: str = FUNCTIONS_HEADER) -> List[families.Health]:
        areas = "app\tproduction\tsrc !*.test.*\ntests\treport\tsrc\n"
        made = project(self, {**files, "areas.tsv": areas, "functions.tsv": functions})
        return made.measure(["--dialect", "typescript", "--areas", "areas.tsv", "--functions-tsv", "functions.tsv"])

    def families_of(self, files: Mapping[str, str], functions: str = FUNCTIONS_HEADER) -> List[families.Health]:
        return measured_only(self.all_families(files, functions))

    def one(self, files: Mapping[str, str], functions: str = FUNCTIONS_HEADER) -> families.Health:
        return only(self.families_of(files, functions))

    def test_a_family_of_distinct_members_scores_0_its_score_frozen_in_a_row_of_its_own(self) -> None:
        h = self.one({"src/fetch.ts": production(LETTERS)})
        self.assertEqual(0, h.score())
        rows = family_rows.rows([h], families.Limits())
        self.assertIn(("family", ROOT, 0.0), rows)
        self.assertIn(("limit", "family", 20.0), rows)

    def test_a_repeated_predicate_and_a_fake_copying_it_score_high_each_finding_named(self) -> None:
        h = self.one({"src/fetch.ts": production(["A", "B", "C", "D"], PREDICATE),
                      "src/fetch.test.ts": 'import type { Fetcher } from "./fetch";\n' + member("Fake", PREDICATE)})
        self.assertEqual({"family-clones": 1, "family-concepts": 1, "family-bypass": 0, "family-over-limit": 0, "family-drift": 2}, counts(h))
        self.assertEqual(100, h.score())

    def test_canned_stubs_object_literals_written_as_the_type_are_scenario_data_never_judged(self) -> None:
        stubs = "".join(stub(f"s{n}") for n in range(1, 7))
        h = self.one({"src/fetch.ts": production(["A"]), "src/fetch.test.ts": 'import type { Fetcher } from "./fetch";\n' + stubs})
        self.assertEqual((7, 1, 0), (h.members, h.judged, h.score()))

    def test_a_typed_object_literal_holding_a_branch_is_judged_as_is_one_a_function_returns_as_the_type(self) -> None:
        branching = '\nexport const s: Fetcher = { get: (url) => (url ? "a" : "b") };\n'
        returned = '\nexport function make(): Fetcher {\n  return { get: (url) => url + "!" };\n}\n'
        self.assertEqual(5, self.one({"src/fetch.ts": production(["A", "B", "C"]) + branching + returned}).judged)

    def test_a_block_every_member_shares_that_holds_no_logic_is_no_clone(self) -> None:
        shape = ('  describe() {\n    return { name: "fetcher", kind: "http", retries: 3, pacing: 1, timeout: 30, agent: "core", version: 2 };\n  }\n')
        h = self.one({"src/fetch.ts": production(LETTERS, shape)})
        self.assertEqual((0, 0), (len(h.clones), h.score()))

    def test_a_data_shape_filled_by_object_literals_is_a_registry_no_family(self) -> None:
        order = "export interface Order {\n  id: string;\n  amount: number;\n}\n"
        literals = "".join(f'export const o{n}: Order = {{ id: "{n}", amount: {n} }};\n' for n in range(1, 7))
        self.assertEqual([], self.families_of({"src/order.ts": order + literals}))

    def test_an_abstract_class_a_throw_only_method_and_an_object_type_are_abstractions_a_concrete_base_is_none(self) -> None:
        abstract = "export abstract class Fetcher {\n  abstract get(url: string): string;\n}\n"
        throwing = 'export class Fetcher {\n  get(url) {\n    throw new Error("not implemented");\n  }\n}\n'
        object_type = "export type Fetcher = { get(url: string): string };\n"
        concrete = "export class Fetcher {\n  get(url: string): string {\n    return url;\n  }\n}\n"
        extending = "".join(member(n, "", "extends Fetcher") for n in LETTERS)
        for root in (abstract, throwing):
            self.assertEqual(1, len(self.families_of({"src/fetch.ts": root + extending})), root)
        self.assertEqual(1, len(self.families_of({"src/fetch.ts": object_type + "".join(member(n) for n in LETTERS)})))
        self.assertEqual([], self.families_of({"src/fetch.ts": concrete + extending}))

    def test_a_sub_abstraction_folds_into_the_topmost_family_as_a_base(self) -> None:
        h = self.one({"src/fetch.ts": FETCHER + PACED + "".join(member(n, "", "implements Paced") for n in LETTERS)})
        self.assertEqual((ROOT, ["Paced"]), (h.family.root.id, [b.name for b in h.family.bases]))

    def test_a_sub_abstraction_holding_fewer_members_is_no_family_of_its_own(self) -> None:
        found = self.all_families({"src/fetch.ts": production(["A", "B", "C"]) + PACED + member("D", "", "implements Paced")})
        self.assertEqual([ROOT], [h.family.root.id for h in found])

    def test_a_clone_between_members_of_two_families_is_counted_once(self) -> None:
        both = "".join(f"\nexport class {n} implements Fetcher, Closer {{\n  get(url: string) {{\n    return url;\n  }}\n  close() {{}}\n{PREDICATE}}}\n"
                       for n in ("A", "B"))
        closers = "".join(f"\nexport class {n} implements Closer {{\n  close() {{\n    return 1;\n  }}\n}}\n" for n in ("F", "G", "H"))
        found = self.families_of({"src/fetch.ts": FETCHER + CLOSER + both + "".join(member(n) for n in "CDE") + closers})
        self.assertEqual((2, 1), (len(found), sum(len(h.clones) for h in found)))

    def test_a_name_two_files_declare_resolves_through_the_relative_import_never_to_the_other(self) -> None:
        members = 'import type { Fetcher } from "../fetch.ts";\n' + "".join(member(n) for n in LETTERS)
        h = self.one({"src/fetch.ts": FETCHER, "src/other/fetch.ts": FETCHER, "src/http/fetchers.ts": members})
        self.assertEqual(ROOT, h.family.root.id)

    def test_helpers_of_one_name_whose_bodies_are_unlike_are_no_concept_nor_is_a_method_the_family_declares(self) -> None:
        unlike = ("\n  isOverload(values: number[]): number {\n    let total = 0;\n    for (const v of values) total += v * 2;\n"
                  "    return total - values.length;\n  }\n")
        declared = PREDICATE.replace("isOverload(code: number, body: string): boolean", "get(code: number, body: string): string")
        self.assertEqual(0, len(self.one({"src/fetch.ts": production(["A", "B", "C"]) + member("D", PREDICATE) + member("E", unlike)}).concepts))
        twins = "".join(f"\nexport class {n} implements Fetcher {{{declared}}}\n" for n in ("D", "E"))
        self.assertEqual(0, len(self.one({"src/fetch.ts": production(["A", "B", "C"]) + twins}).concepts))

    def test_one_member_set_under_two_roots_is_one_family_and_a_clone_between_them_is_counted_once(self) -> None:
        both = "".join(f"\nexport class {n} implements Fetcher, Closer {{\n  get(url: string) {{\n    return url;\n  }}\n  close() {{}}\n"
                       f"{PREDICATE if n < 'C' else ''}}}\n" for n in LETTERS)
        found = self.families_of({"src/fetch.ts": FETCHER + CLOSER + both})
        self.assertEqual((1, 1), (len(found), len(found[0].clones)))

    def test_a_member_function_past_a_method_limit_is_over_limit(self) -> None:
        tsv = FUNCTIONS_HEADER + "src/fetch.ts\t20\twalk\tapp\t2\t3\t0\t57\n"
        h = self.one({"src/fetch.ts": production(LETTERS)}, tsv)
        self.assertEqual((["method-lines 57"], 10), ([o.what for _, o in h.over_limit], h.score()))

    def test_three_members_sharing_a_clone_are_measured_three_alone_are_not(self) -> None:
        self.assertEqual(1, len(self.families_of({"src/fetch.ts": production(["A", "B"], PREDICATE) + member("C")})))
        self.assertEqual([], self.families_of({"src/fetch.ts": production(["A", "B", "C"])}))

    def test_a_decorator_skipping_the_forwarding_base_is_bypass_scored_as_a_share(self) -> None:
        forwarding = ("export abstract class Forwarding implements Fetcher {\n  constructor(readonly inner: Fetcher) {}\n"
                      "  abstract get(url: string): string;\n}\n")

        def wrapper(name: str, parent: str) -> str:
            call = " super(inner);" if parent.startswith("extends") else ""
            return (f"\nexport class {name} {parent} {{\n  constructor(readonly inner: Fetcher) {{{call}}}\n"
                    f"  get(url: string) {{\n    return this.inner.get(url);\n  }}\n}}\n")
        h = self.one({"src/fetch.ts": FETCHER + forwarding + wrapper("Paced", "extends Forwarding") + wrapper("Logged", "implements Fetcher")
                      + "".join(member(n) for n in "ABC")})
        self.assertEqual((["Logged"], 2, 10), ([m.name for m in h.bypassing], len(h.wrapping), h.score()))

    def test_a_svelte_file_s_script_block_is_read_with_its_lines_kept(self) -> None:
        component = ("<script lang=\"ts\">\n" + production(LETTERS) + "</script>\n<p>markup</p>\n")
        h = self.one({"src/Widget.svelte": component})
        self.assertEqual(("src/Widget.svelte:Fetcher", 5), (h.family.root.id, h.members))

    def test_the_function_measure_of_the_member_files_is_taken_when_no_tsv_is_given(self) -> None:
        long_method = "  walk(x: number): number {\n    let t = 0;\n" + "".join(f"    if (x > {i}) {{ t += {i}; }} else {{ t -= {i}; }}\n" for i in range(30)) + "    return t;\n  }\n"
        areas = "app\tproduction\tsrc\n"
        made = project(self, {"src/fetch.ts": production(["A", "B", "C", "D"], long_method) + member("E"), "areas.tsv": areas})
        h = only(measured_only(made.measure(["--dialect", "typescript", "--areas", "areas.tsv"])))
        self.assertEqual((4, {"cognitive", "cyclomatic"}), (len({m.id for m, _ in h.over_limit}), {o.what.split()[0] for _, o in h.over_limit}))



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


def read_facts(case: unittest.TestCase, dialect: str, sources: Mapping[str, str]) -> Dict[str, Dict[str, Any]]:
    made = project(case, sources)
    node = family_js_run.Node(js_tools.Toolchain.here(), made.files, made.directory)
    facts: Dict[str, Dict[str, Any]] = family_js_run.read_facts(node, family_js.DIALECTS[dialect], sorted(sources), made.directory)
    return facts


def types_named(facts: Mapping[str, Mapping[str, Any]], path: str) -> Dict[str, Dict[str, Any]]:
    return {t["name"] or f"@{t['start']}": t for t in facts[path]["types"]}


@unittest.skipUnless(NODE, "node and npm are needed to run the readers")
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


@unittest.skipUnless(NODE, "node and npm are needed to run the readers")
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


@unittest.skipUnless(NODE, "node and npm are needed to run the readers")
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
