"""THE CONCEPT GATE (concept_gate.py over the measure and the baseline engine), run as a tool over a scratch repository: off until a
registry opts in, a group frozen then held, a NEW concept duplicate refused (the gate going red on the mutation it exists for),
a fall recorded, a kept pair, and the reads that are no verdict."""
from __future__ import annotations

import unittest
from typing import Dict, Optional, Tuple

from scratch_git import ScratchRepositoryCase

BASELINE = "quality/concept-baseline.tsv"
EXCEPTIONS = "quality/concept-exceptions.tsv"
REGISTRY = (f"setting\tpython-roots\tsrc\nsetting\tconcept-baseline\t{BASELINE}\nfloor\t{BASELINE}:concept-files\t2\n"
            f"setting\tconcept-exceptions\t{EXCEPTIONS}\ntable\t{EXCEPTIONS}\ttrailers=Duplication:concepts;limited=yes\n")
CHECK = '''
import subprocess
def evaluate(target):
    out = subprocess.run(["tool", "eval", "--json", target], capture_output=True, text=True)
    if out.returncode != 0:
        raise Unreadable(f"{target}: would not evaluate: {out.stderr.strip()[-400:]}")
    return json.loads(out.stdout)
'''
OTHER = '''
def total(rows):
    kept = [row for row in rows if row.amount > 0 and not row.void]
    return sum(row.amount for row in kept) / max(len(kept), 1)
'''


def renamed(text: str) -> str:
    """`CHECK` written again with other names and messages: the mutation the gate exists to refuse."""
    return (text.replace("evaluate(target)", "listing(name)").replace("target", "name").replace("out", "result")
            .replace("would not evaluate", "could not list"))


class ConceptGate(ScratchRepositoryCase):
    def gate(self, command: str, *argv: str) -> Tuple[int, str]:
        return self.run_module("concept_gate", command, *argv)

    def baseline(self) -> str:
        return self.text(BASELINE)

    def frozen(self, files: Dict[str, Optional[str]]) -> None:
        self.commit({"ratchets.tsv": REGISTRY, **files}, "files")
        code, out = self.gate("update")
        self.assertEqual(0, code, out)
        self.commit({BASELINE: self.baseline()}, "baseline")


class Verdicts(ConceptGate):
    def test_a_registry_that_does_not_opt_in_has_no_gate(self) -> None:
        self.commit({"ratchets.tsv": "setting\tpython-roots\tsrc\n", "src/a.py": CHECK}, "files")
        code, out = self.gate("check")
        self.assertEqual(2, code, out)
        self.assertIn("no `setting concept-baseline`", out)

    def test_a_group_is_frozen_then_held(self) -> None:
        self.frozen({"src/a.py": CHECK, "src/b.py": renamed(CHECK), "src/c.py": OTHER})
        self.assertIn("concepts\tsrc/a.py\t1\nconcepts\tsrc/b.py\t1\n", self.baseline())
        self.assertEqual(0, self.gate("check")[0])

    def test_a_new_concept_duplicate_is_refused(self) -> None:
        self.frozen({"src/a.py": CHECK, "src/c.py": OTHER})
        self.assertEqual(0, self.gate("check")[0])
        self.commit({"src/d.py": renamed(CHECK)}, "the same concept again, renamed")
        code, out = self.gate("check")
        self.assertEqual(1, code, out)
        self.assertIn("concepts src/d.py", out)

    def test_no_trailer_admits_a_rise(self) -> None:
        self.frozen({"src/a.py": CHECK, "src/c.py": OTHER})
        base = self.commit({"src/c.py": OTHER + "\n"}, "base")
        why = "the second tool is copied alone onto a host with no shared library to import from"
        self.commit({"src/d.py": renamed(CHECK)}, "again\n\nDuplication: " + why)
        code, out = self.gate("update", "--range", f"{base}..HEAD")
        self.assertEqual(1, code, out)
        # the rise written into the baseline by hand and committed with the kind's trailer: still no admission
        self.commit({BASELINE: self.baseline() + "concepts\tsrc/d.py\t1\n"}, "baseline\n\nDuplication: " + why)
        code, out = self.gate("check", "--range", f"{base}..HEAD")
        self.assertEqual(1, code, out)
        self.assertIn("concepts src/d.py raised <=0 -> 1", out)

    def test_groups_name_both_places_and_why(self) -> None:
        self.frozen({"src/a.py": CHECK, "src/b.py": renamed(CHECK), "src/c.py": OTHER})
        code, out = self.gate("groups")
        self.assertEqual(0, code, out)
        self.assertIn("src/a.py:3-7 evaluate ; src/b.py:3-7 listing", out)
        self.assertIn("names target->name", out)

    def test_a_fall_is_refused_until_update_records_it(self) -> None:
        self.frozen({"src/a.py": CHECK, "src/b.py": renamed(CHECK), "src/c.py": OTHER})
        self.commit({"src/b.py": "def mean(rows):\n    return len(rows)\n"}, "extracted")
        code, out = self.gate("check")
        self.assertEqual(1, code, out)
        self.assertEqual(0, self.gate("update")[0])
        self.assertNotIn("src/b.py", self.baseline())

    def test_a_kept_pair_is_a_dated_row_of_the_exceptions_table(self) -> None:
        self.commit({"ratchets.tsv": REGISTRY, "src/a.py": CHECK, "src/c.py": OTHER, BASELINE: ""}, "files")
        self.assertEqual(0, self.gate("update")[0])
        why = "two tools on purpose: each is copied alone onto a host with no shared library to import from"
        self.commit({BASELINE: self.baseline(), "src/b.py": renamed(CHECK),
                     EXCEPTIONS: f"concepts\tsrc/a.py\t2026-12-23\t{why}\t1\nconcepts\tsrc/b.py\t2026-12-23\t{why}\t1\n"}, "kept\n\nDuplication: " + why)
        code, out = self.gate("check")
        self.assertEqual(0, code, out)

    def test_extracting_one_member_of_three_is_a_fall(self) -> None:
        third = CHECK.replace("evaluate(target)", "probe(thing)").replace("target", "thing").replace("out", "res")
        self.frozen({"src/a.py": CHECK, "src/b.py": renamed(CHECK), "src/c.py": third, "src/o.py": OTHER})
        self.commit({"src/c.py": "def mean(rows):\n    return len(rows)\n"}, "c extracted")
        code, out = self.gate("check")
        self.assertEqual(1, code, out)
        self.assertNotIn("past the limit", out)  # refused only until the fall is recorded
        self.assertIn("concepts src/c.py 1 -> within the limit", out)
        self.assertEqual(0, self.gate("update")[0])
        self.assertIn("concepts\tsrc/a.py\t1\n", self.baseline())
        self.assertNotIn("src/c.py", self.baseline())

    def test_an_unrelated_edit_moves_no_row(self) -> None:
        pair = OTHER.replace("total(rows)", "mean(items)").replace("rows", "items").replace("row", "item")
        self.frozen({"src/a.py": CHECK, "src/b.py": renamed(CHECK), "src/c.py": OTHER, "src/d.py": pair})
        self.commit({"src/e.py": "def unrelated(x):\n    return x\n"}, "an unrelated edit")
        self.assertEqual(0, self.gate("check")[0])

    def test_a_file_holding_two_members_counts_both(self) -> None:
        self.frozen({"src/a.py": CHECK + renamed(CHECK), "src/c.py": OTHER})
        self.assertIn("concepts\tsrc/a.py\t2\n", self.baseline())

    def test_a_source_that_does_not_parse_is_no_verdict_naming_it(self) -> None:
        self.frozen({"src/a.py": CHECK, "src/b.py": renamed(CHECK), "src/c.py": OTHER})
        self.commit({"src/b.py": renamed(CHECK) + "\ndef broken(:\n"}, "broken")
        code, out = self.gate("check")
        self.assertEqual(2, code, out)
        self.assertIn("src/b.py", out)

    def test_a_source_nested_too_deep_is_no_verdict_naming_it(self) -> None:
        self.frozen({"src/a.py": CHECK, "src/c.py": OTHER})
        self.commit({"src/d.py": "def f(x):\n    y = x\n    return " + "+".join(["x"] * 3000) + "\n"}, "deep")
        code, out = self.gate("check")
        self.assertEqual(2, code, out)
        self.assertIn("src/d.py", out)

    def test_fewer_files_than_the_floor_is_no_verdict(self) -> None:
        self.frozen({"src/a.py": CHECK, "src/c.py": OTHER})
        self.commit({"src/c.py": None}, "one file left")
        code, out = self.gate("check")
        self.assertEqual(2, code, out)


if __name__ == "__main__":
    unittest.main()
