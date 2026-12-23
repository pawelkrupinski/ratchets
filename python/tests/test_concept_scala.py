"""THE SCALA UNITS in the concept gate (concept_scala.py reading the file ratchets.quality.ConceptUnits writes; the reader's own
shapes are jvm/src/test/scala/ratchets/quality/ConceptUnitsTest.scala's): a Scala duplicate held like any other, the reads that
are no verdict (no file, a source unread, unseen or changed since), and a language joining a frozen baseline -- frozen at what it
measures, refused until recorded -- including the v0.39.0 baseline's one `all` total giving way to the languages' rows."""
from __future__ import annotations

import hashlib
import json
import unittest
from typing import Dict, List, Optional, Tuple

from ratchets import concept_gate
from scratch_git import ScratchRepositoryCase
from test_concept_gate import CHECK, OTHER, renamed

BASELINE = "quality/concept-baseline.tsv"
UNITS = "target/self/concept-units.json"
REGISTRY = (f"setting\tpython-roots\tsrc\nsetting\tconcept-baseline\t{BASELINE}\nfloor\t{BASELINE}:concept-files\t2\n"
            "setting\tconcept-languages\tpy scala\n")
PY_ONLY = REGISTRY.replace("py scala", "py")
LOADER = "object Crates {\n  def labelsOf(id: String) = {\n    val rows = store.find(id)\n    rows.map(_.label)\n  }\n}\n"
COUNTER = "object Counts {\n  def total(xs: Seq[Int]) = xs.sum\n}\n"
# the shape of a loader (the reader's tokens, abridged): 44 tokens holding a decision, renamed copies alike
SHAPE = (["Term.Block", "Defn.Val", "$1", "Term.Apply", "Term.Select", "store", ".find", "$0", "Term.If", "Term.Select", "$1",
          ".isEmpty", "Term.Apply", "Term.Select", "log", ".warn", "Term.Interpolate", "s", "<str>", "$0", "<str>"]
         + ["Term.Apply", "Term.Select", "Term.Apply", "Term.Select", "$1", ".filter", "Term.AnonymousFunction", "Term.Select",
            "Term.Placeholder", ".active", ".map", "Term.Function", "$2", "Term.Select", "Term.Select", "$2", ".label", ".trim",
            "Term.ApplyInfix", "<num>", "+", "<num>", "$2"])


def unit_row(file: str, name: str, shape: List[str]) -> Dict[str, object]:
    return {"file": file, "name": name, "start": 2, "end": 5, "shape": shape, "lines": [3] * len(shape),
            "bound": ["id", "rows", "row"], "literals": ['"no labels "', '""', "1", "2"], "statements": 3, "logic": True}


def units_file(sources: Dict[str, str], copies: List[str], unread: Optional[Dict[str, str]] = None) -> str:
    """The reader's object over `sources`: each of `copies` holding the loader's shape."""
    return json.dumps({"sources": [{"sha256": hashlib.sha256(t.encode()).hexdigest(), "path": p} for p, t in sources.items()],
                       "unread": unread or {}, "units": [unit_row(p, "Crates.labelsOf", SHAPE) for p in copies]})


A = "lib/src/main/scala/a/Crates.scala"
B = "lib/src/main/scala/b/Shelves.scala"
C = "lib/src/main/scala/c/Counts.scala"
SCALA = {A: LOADER, B: LOADER.replace("Crates", "Shelves"), C: COUNTER}


class ScalaConcepts(ScratchRepositoryCase):
    def gate(self, command: str, *argv: str) -> Tuple[int, str]:
        return self.run_module("concept_gate", command, *argv)

    def scala(self, copies: List[str], unread: Optional[Dict[str, str]] = None, sources: Optional[Dict[str, str]] = None) -> None:
        self.write(UNITS, units_file(SCALA if sources is None else sources, copies, unread))

    def recorded(self) -> None:
        code, out = self.gate("update")
        self.assertEqual(0, code, out)
        self.commit({BASELINE: self.text(BASELINE)}, "baseline")

    def test_a_scala_duplicate_is_frozen_then_a_new_one_refused(self) -> None:
        self.commit({"ratchets.tsv": REGISTRY, "src/c.py": OTHER, **SCALA}, "files")
        self.scala([A, B])
        self.recorded()
        self.assertIn("concepts-total\tscala\t2\n", self.text(BASELINE))
        self.assertIn(f"concepts\t{A}\t1\n", self.text(BASELINE))
        self.assertEqual(0, self.gate("check")[0])
        self.scala([A, B, C])  # a third copy
        code, out = self.gate("check")
        self.assertEqual(1, code, out)
        self.assertIn("concepts-total scala: 3, past its baseline 2", out)
        self.assertIn(f"concepts {C} 0 -> 1", out)

    def test_no_units_file_is_no_verdict(self) -> None:
        self.commit({"ratchets.tsv": REGISTRY, "src/c.py": OTHER, **SCALA}, "files")
        code, out = self.gate("check")
        self.assertEqual(2, code, out)
        self.assertIn(f"no Scala concept units at {UNITS}", out)

    def test_a_source_the_reader_could_not_parse_is_no_verdict_naming_it(self) -> None:
        self.commit({"ratchets.tsv": REGISTRY, "src/c.py": OTHER, **SCALA}, "files")
        self.scala([A, B], unread={C: f"{C}:2: illegal start of simple expression"})
        code, out = self.gate("check")
        self.assertEqual(2, code, out)
        self.assertIn(f"{C}: could not read its concept units: {C}:2: illegal start", out)

    def test_a_source_changed_since_its_units_were_written_is_no_verdict(self) -> None:
        self.commit({"ratchets.tsv": REGISTRY, "src/c.py": OTHER, **SCALA}, "files")
        self.scala([A, B])
        self.write(B, SCALA[B] + "// edited\n")
        code, out = self.gate("check")
        self.assertEqual(2, code, out)
        self.assertIn(f"{B}: changed since its units were written", out)

    def test_a_tracked_source_the_reader_did_not_read_is_no_verdict(self) -> None:
        late = "lib/src/main/scala/d/Late.scala"
        self.commit({"ratchets.tsv": REGISTRY, "src/c.py": OTHER, **SCALA, late: COUNTER}, "files")
        self.scala([A, B])
        code, out = self.gate("check")
        self.assertEqual(2, code, out)
        self.assertIn(f"{late}: a production source the units file does not hold", out)

    def test_a_new_module_the_units_file_does_not_hold_is_no_verdict(self) -> None:
        self.commit({"ratchets.tsv": REGISTRY, "src/c.py": OTHER, **SCALA}, "files")
        self.scala([A, B])
        self.recorded()
        new = "other/src/main/scala/x/Copy.scala"
        self.commit({new: LOADER.replace("Crates", "Copies")}, "a new module holding a third copy; the units file not rewritten")
        code, out = self.gate("check")
        self.assertEqual(2, code, out)
        self.assertIn(f"{new}: a production source the units file does not hold", out)

    def test_a_units_file_of_named_sources_is_no_verdict_for_the_rest(self) -> None:
        self.commit({"ratchets.tsv": REGISTRY, "src/c.py": OTHER, **SCALA}, "files")
        self.scala([A, B], sources={A: SCALA[A], B: SCALA[B]})  # the main run over two named sources
        code, out = self.gate("check")
        self.assertEqual(2, code, out)
        self.assertIn(f"{C}: a production source the units file does not hold", out)

    def test_an_empty_units_file_is_no_verdict_never_a_fall(self) -> None:
        self.commit({"ratchets.tsv": REGISTRY, "src/c.py": OTHER, **SCALA}, "files")
        self.scala([A, B])
        self.recorded()
        self.write(UNITS, json.dumps({"sources": [], "unread": {}, "units": []}))
        for command in ("check", "update"):
            code, out = self.gate(command)
            self.assertEqual(2, code, out)
            self.assertIn(f"{A}: a production source the units file does not hold", out)
        self.assertIn("concepts-total\tscala\t2\n", self.text(BASELINE))

    def test_a_scala_language_with_no_production_source_is_no_verdict(self) -> None:
        self.commit({"ratchets.tsv": REGISTRY, "src/a.py": CHECK, "src/c.py": OTHER}, "no Scala at all")
        self.scala([], sources={})
        code, out = self.gate("check")
        self.assertEqual(2, code, out)
        self.assertIn("read no scala source", out)

    def test_a_source_of_an_excluded_module_is_neither_expected_nor_held(self) -> None:
        tools = "tools/src/main/scala/t/Tool.scala"
        rules = "excluded-module\ttools\tthe build's own tooling, shipped nowhere\n"
        self.commit({"ratchets.tsv": REGISTRY, "src/c.py": OTHER, **SCALA, tools: COUNTER,
                     "quality/baselines/measure-rules.tsv": rules}, "files")
        self.scala([A, B])
        self.assertEqual(0, self.gate("update")[0])
        self.scala([A, B], sources={**SCALA, tools: COUNTER})
        code, out = self.gate("check")
        self.assertEqual(2, code, out)
        self.assertIn(f"{tools}: in the units file but no tracked production source", out)

    def test_a_language_joining_is_refused_until_recorded_then_frozen_without_a_trailer(self) -> None:
        self.commit({"ratchets.tsv": PY_ONLY, "src/a.py": CHECK, "src/b.py": renamed(CHECK), "src/c.py": OTHER, **SCALA}, "files")
        self.recorded()
        base = self.commit({"ratchets.tsv": REGISTRY}, "the gate reads Scala too")
        self.scala([A, B])
        code, out = self.gate("check")
        self.assertEqual(1, code, out)
        self.assertIn("concepts-total scala new at 2", out)
        self.recorded()
        code, out = self.gate("check", "--range", f"{base}..HEAD")
        self.assertEqual(0, code, out)
        self.assertIn("concepts-total\tpy\t2\nconcepts-total\tscala\t2\n", self.text(BASELINE))

    def test_a_v0390_total_gives_way_to_the_languages_rows_it_holds(self) -> None:
        self.commit({"ratchets.tsv": PY_ONLY, "src/a.py": CHECK, "src/b.py": renamed(CHECK), "src/c.py": OTHER, **SCALA,
                     BASELINE: "limit\tconcepts-total\t0\nconcepts-total\tall\t2\n"}, "a v0.39.0 baseline")
        base = self.commit({"ratchets.tsv": REGISTRY}, "the bump, Scala named in the same commit")
        self.scala([A, B])
        self.recorded()
        code, out = self.gate("check", "--range", f"{base}..HEAD")
        self.assertEqual(0, code, out)
        self.assertNotIn("concepts-total\tall", self.text(BASELINE))

    def test_a_v0390_total_does_not_admit_more_python_than_it_held(self) -> None:
        self.commit({"ratchets.tsv": PY_ONLY, "src/a.py": CHECK, "src/b.py": renamed(CHECK), "src/c.py": OTHER, **SCALA,
                     BASELINE: "limit\tconcepts-total\t0\nconcepts-total\tall\t1\n"}, "a v0.39.0 baseline")
        self.commit({"ratchets.tsv": REGISTRY}, "the bump")
        self.scala([A, B])
        code, out = self.gate("update")
        self.assertEqual(1, code, out)
        self.assertIn("concepts-total py raised", out)
        self.assertIn("concepts-total all 1 (v0.39.0) covered py, which now hold 2: migrate first", out)

    def test_a_language_v0390_did_not_read_joins_frozen_in_the_bump_commit(self) -> None:
        self.commit({"ratchets.tsv": PY_ONLY, "src/a.py": CHECK, "src/b.py": renamed(CHECK), "src/c.py": OTHER,
                     BASELINE: "limit\tconcepts-total\t0\nconcepts-total\tall\t2\n"}, "a py-only v0.39.0 baseline")
        js = ("export function f(rows) {\n  const out = [];\n  for (const r of rows) { if (r.active) { out.push(r.label.trim() + 1); } }\n"
              "  log.warn(`n ${out.length}`);\n  return out.filter(x => x.length > 2).map(x => x + 'a');\n}\n")
        registry = PY_ONLY.replace("concept-languages\tpy", "concept-languages\tpy js") + "setting\tconcept-js-roots\tweb\n"
        base = self.commit({"ratchets.tsv": registry, "web/a.js": js, "web/b.js": js.replace("f(", "g(").replace("rows", "items")},
                           "the bump names js, which holds a copy")
        self.recorded()
        code, out = self.gate("check", "--range", f"{base}~1..HEAD")
        self.assertEqual(0, code, out)
        self.assertIn("concepts-total\tjs\t2\nconcepts-total\tpy\t2\n", self.text(BASELINE))


class V0390Coverage(unittest.TestCase):
    """Which languages a v0.39.0 `all` total covered: the registry's at the newest baseline holding it, read only there."""

    def test_the_newest_baseline_holding_the_total_names_its_registry(self) -> None:
        migrated = ("limit\tconcepts-total\t0\nconcepts-total\tpy\t2\n", lambda: self.fail("a migrated baseline's registry was read"))
        legacy = ("limit\tconcepts-total\t0\nconcepts-total\tall\t2\n", lambda: "setting\tconcept-languages\tpy js\n")
        self.assertEqual(("py", "js"), concept_gate.covered_by(iter([migrated, legacy])))

    def test_a_registry_naming_no_language_covered_python_alone(self) -> None:
        self.assertEqual(("py",), concept_gate.covered_by([("concepts-total\tall\t1\n", lambda: "")]))

    def test_no_committed_total_covered_at_most_v0390s_own_two(self) -> None:
        self.assertEqual(("py", "js"), concept_gate.covered_by([]))
