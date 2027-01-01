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

THIRD = CHECK.replace("evaluate(target)", "probe(thing)").replace("target", "thing").replace("out", "res")  # a third copy
PAD = "\n".join(f"def pad{n}(rows):\n    return len(rows) + {n}\n" for n in range(8))  # what keeps a split file a file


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


    def kept_in_a_and_b(self, b_source: str) -> None:
        """a.py frozen alone, then b.py committed with a dated exception row for each of the two files (limit 1)."""
        self.commit({"ratchets.tsv": REGISTRY, "src/a.py": CHECK, "src/c.py": OTHER, BASELINE: ""}, "files")
        self.assertEqual(0, self.gate("update")[0])
        why = "two tools on purpose: each is copied alone onto a host with no shared library to import from"
        self.commit({BASELINE: self.baseline(), "src/b.py": b_source,
                     EXCEPTIONS: f"concepts\tsrc/a.py\t2026-12-23\t{why}\t1\nconcepts\tsrc/b.py\t2026-12-23\t{why}\t1\n"},
                    "kept\n\nDuplication: " + why)


class Verdicts(ConceptGate):
    def test_a_registry_that_does_not_opt_in_has_no_gate(self) -> None:
        self.commit({"ratchets.tsv": "setting\tpython-roots\tsrc\n", "src/a.py": CHECK}, "files")
        code, out = self.gate("check")
        self.assertEqual(2, code, out)
        self.assertIn("no `setting concept-baseline`", out)

    def test_a_group_is_frozen_then_held(self) -> None:
        self.frozen({"src/a.py": CHECK, "src/b.py": renamed(CHECK), "src/c.py": OTHER})
        self.assertIn("concepts-total\tpy\t2\n", self.baseline())
        self.assertIn("concepts\tsrc/a.py\t1\nconcepts\tsrc/b.py\t1\n", self.baseline())
        self.assertEqual(0, self.gate("check")[0])

    def test_a_new_concept_duplicate_is_refused(self) -> None:
        self.frozen({"src/a.py": CHECK, "src/c.py": OTHER})
        self.assertEqual(0, self.gate("check")[0])
        self.commit({"src/d.py": renamed(CHECK)}, "the same concept again, renamed")
        code, out = self.gate("check")
        self.assertEqual(1, code, out)
        self.assertIn("concepts-total py: 2, past its baseline 0", out)
        self.assertIn("concepts src/d.py 0 -> 1", out)  # where the duplicate went

    def test_a_new_duplicate_recorded_in_its_own_commit_is_refused(self) -> None:
        self.frozen({"src/a.py": CHECK, "src/c.py": OTHER})
        self.commit({"src/d.py": renamed(CHECK)}, "the same concept again, renamed")
        code, out = self.gate("update")
        self.assertEqual(1, code, out)
        self.assertIn("new duplication in new places", out)
        self.assertNotIn("src/d.py", self.baseline())

    def test_no_trailer_admits_a_rise(self) -> None:
        self.frozen({"src/a.py": CHECK, "src/c.py": OTHER})
        base = self.commit({"src/c.py": OTHER + "\n"}, "base")
        why = "the second tool is copied alone onto a host with no shared library to import from"
        self.commit({"src/d.py": renamed(CHECK)}, "again\n\nDuplication: " + why)
        code, out = self.gate("update", "--range", f"{base}..HEAD")
        self.assertEqual(1, code, out)
        # the rise written into the baseline by hand and committed with the kind's trailer: still no admission
        raised = self.baseline().replace("concepts-total\tpy\t0\n", "concepts-total\tpy\t2\n")
        self.commit({BASELINE: raised + "concepts\tsrc/d.py\t1\n"}, "baseline\n\nDuplication: " + why)
        code, out = self.gate("check", "--range", f"{base}..HEAD")
        self.assertEqual(1, code, out)
        self.assertIn("concepts-total py raised 0 -> 2", out)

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
        self.assertIn("concepts-total py 2 -> 0", out)
        self.assertEqual(0, self.gate("update")[0])
        self.assertNotIn("src/b.py", self.baseline())

    def test_a_kept_pair_is_a_dated_row_of_the_exceptions_table(self) -> None:
        self.kept_in_a_and_b(b_source=renamed(CHECK))
        code, out = self.gate("check")
        self.assertEqual(0, code, out)

    def test_a_kept_file_past_its_limit_is_refused(self) -> None:
        self.kept_in_a_and_b(b_source=renamed(CHECK) + renamed(CHECK).replace("listing", "names"))
        code, out = self.gate("check")
        self.assertEqual(1, code, out)
        self.assertIn("concepts src/b.py: ", out)
        self.assertNotIn("concepts src/a.py: ", out)

    def test_extracting_one_member_of_three_is_a_fall(self) -> None:
        self.frozen({"src/a.py": CHECK, "src/b.py": renamed(CHECK), "src/c.py": THIRD, "src/o.py": OTHER})
        self.commit({"src/c.py": "def mean(rows):\n    return len(rows)\n"}, "c extracted")
        code, out = self.gate("check")
        self.assertEqual(1, code, out)
        self.assertNotIn("past", out)  # refused only until the fall is recorded
        self.assertIn("concepts-total py 3 -> 2", out)
        self.assertEqual(0, self.gate("update")[0])
        self.assertIn("concepts-total\tpy\t2\n", self.baseline())
        self.assertNotIn("src/c.py", self.baseline())

    def held_then_recorded(self) -> None:
        """The total held (check 0 with no update), then the file rows re-recorded."""
        code, out = self.gate("check")
        self.assertEqual(0, code, out)
        code, out = self.gate("update")
        self.assertEqual(0, code, out)

    def test_moving_a_member_into_a_new_file_is_no_rise(self) -> None:
        self.frozen({"src/a.py": CHECK + PAD, "src/b.py": renamed(CHECK), "src/o.py": OTHER})
        self.commit({"src/a.py": PAD, "src/a_eval.py": CHECK}, "a split")
        self.held_then_recorded()
        self.assertIn("concepts\tsrc/a_eval.py\t1\nconcepts\tsrc/b.py\t1\n", self.baseline())
        self.assertNotIn("src/a.py\t", self.baseline())

    def test_moving_a_member_into_the_file_of_its_copy_is_no_rise(self) -> None:
        self.frozen({"src/a.py": CHECK + PAD, "src/b.py": renamed(CHECK), "src/o.py": OTHER})
        self.commit({"src/a.py": PAD, "src/b.py": renamed(CHECK) + CHECK.replace("import subprocess", "")}, "moved into b")
        self.held_then_recorded()
        self.assertIn("concepts\tsrc/b.py\t2\n", self.baseline())

    def test_a_git_mv_is_no_rise(self) -> None:
        self.frozen({"src/a.py": CHECK + PAD, "src/b.py": renamed(CHECK), "src/o.py": OTHER})
        self.commit({"src/a.py": None, "src/a2.py": CHECK + PAD}, "renamed")
        self.held_then_recorded()
        self.assertIn("concepts\tsrc/a2.py\t1\n", self.baseline())

    def test_a_helper_still_matching_the_copy_left_is_a_fall(self) -> None:
        self.frozen({"src/a.py": CHECK, "src/b.py": renamed(CHECK), "src/c.py": THIRD, "src/o.py": OTHER})
        caller = "from helper import run_tool\ndef evaluate(target):\n    return run_tool(['eval', '--json', target], target)\n"
        self.commit({"src/helper.py": CHECK.replace("evaluate(target)", "run_tool(target)"), "src/a.py": caller,
                     "src/b.py": caller.replace("evaluate", "listing")}, "a and b call a helper, c left")
        code, out = self.gate("check")
        self.assertEqual(1, code, out)
        self.assertIn("concepts-total py 3 -> 2", out)  # a fall, refused only until recorded
        self.assertEqual(0, self.gate("update")[0])
        self.assertIn("concepts\tsrc/c.py\t1\nconcepts\tsrc/helper.py\t1\n", self.baseline())

    def swapped_pair(self) -> str:
        """The pair a/b fixed, another written in d/e (new files) in one commit: the total holds at 2; returns the commit before."""
        self.frozen({"src/a.py": CHECK, "src/b.py": renamed(CHECK), "src/o.py": "def one(x):\n    return x\n"})
        start = self.commit({"src/o.py": "def one(x):\n    return x\n\n"}, "start")
        self.commit({"src/b.py": "def mean(rows):\n    return len(rows)\n", "src/d.py": OTHER,
                     "src/e.py": OTHER.replace("total(rows)", "avg(items)").replace("rows", "items").replace("row", "item")},
                    "fix one pair, add another")
        return start

    def test_fixing_one_pair_and_adding_another_in_new_files_is_refused(self) -> None:
        start = self.swapped_pair()
        code, out = self.gate("check", "--range", f"{start}..HEAD")
        self.assertEqual(1, code, out)
        self.assertIn("new duplication in new places", out)
        self.assertIn("src/d.py:3-4 total ; src/e.py:3-4 avg", out)
        code, out = self.gate("update")
        self.assertEqual(1, code, out)
        self.assertIn("new duplication in new places", out)
        self.assertNotIn("src/d.py", self.baseline())

    def test_a_split_moving_one_member_into_a_new_file_is_not_new_places(self) -> None:
        self.frozen({"src/a.py": CHECK + PAD, "src/b.py": renamed(CHECK), "src/o.py": OTHER})
        start = self.commit({"src/o.py": OTHER + "\n"}, "start")
        self.commit({"src/a.py": PAD, "src/a_eval.py": CHECK}, "a split")
        self.held_then_recorded()
        self.commit({BASELINE: self.baseline()}, "recorded")
        code, out = self.gate("check", "--range", f"{start}..HEAD")
        self.assertEqual(0, code, out)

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


SWIFT = """func load(_ id: String) throws -> Item {
    let reply = try client.get(path: "items", id: id)
    if reply.status != 200 { throw Failure.status(reply.status) }
    let found = try decoder.decode(Item.self, from: reply.body)
    return found
}
"""


class MobileLanguages(ConceptGate):
    def swift_registry(self, extra: str = "") -> str:
        return REGISTRY + "setting\tconcept-languages\tpy swift\n" + extra

    def test_swift_joining_is_frozen_then_a_renamed_copy_is_refused(self) -> None:
        self.commit({"ratchets.tsv": self.swift_registry(), "src/a.py": OTHER, "src/c.py": OTHER.replace("total", "sum"),
                     "ios/A.swift": SWIFT}, "files")
        code, out = self.gate("update")
        self.assertEqual(0, code, out)
        self.assertIn("concepts-total\tswift\t0\n", self.baseline())
        self.commit({BASELINE: self.baseline()}, "baseline")
        self.commit({"ios/B.swift": SWIFT.replace("load", "fetch").replace("reply", "answer")}, "again")
        code, out = self.gate("check")
        self.assertEqual(1, code, out)
        self.assertIn("concepts-total swift: 2, past its baseline 0", out)

    def test_design_source_rows_narrow_the_files_held(self) -> None:
        self.commit({"ratchets.tsv": self.swift_registry("design-source\tswift:prefix\tios/App/\n"), "src/a.py": OTHER,
                     "src/b.py": OTHER, "ios/App/A.swift": SWIFT, "ios/Other/B.swift": SWIFT}, "files")
        code, out = self.gate("rows")
        self.assertEqual(0, code, out)
        self.assertIn("concepts-total\tswift\t0\n", out)

    def test_an_unshipped_swift_source_is_not_read(self) -> None:
        # mobile_source_rules.is_production_source: a test target, test support, a file wholly inside `#if DEBUG`
        self.commit({"ratchets.tsv": self.swift_registry(), "src/a.py": OTHER, "src/b.py": OTHER, "ios/App/A.swift": SWIFT,
                     "ios/AppUITests/B.swift": SWIFT, "ios/KitTestSupport/C.swift": SWIFT,
                     "ios/App/Hooks.swift": f"import Foundation\n#if DEBUG\n{SWIFT}#endif\n"}, "files")
        code, out = self.gate("rows")
        self.assertEqual(0, code, out)
        self.assertIn("concepts-total\tswift\t0\n", out)

if __name__ == "__main__":
    unittest.main()
