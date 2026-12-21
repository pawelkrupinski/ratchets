"""The family measure over Python, its one rule set (rules pinned one by one in test_family_rules): the cases of the Scala measure's FamiliesTest that Python can write, plus Python's own spellings of an abstraction, and the rows a
quality report merges."""
from __future__ import annotations

import unittest
from typing import Dict, List

from ratchets import families, family_python, family_python_run, family_rows

ROOT = "bin/fetch.py:Fetcher"
ABSTRACT = "from abc import ABC, abstractmethod\n\n\nclass Fetcher(ABC):\n    @abstractmethod\n    def get(self, url: str) -> str:\n        ...\n"
PREDICATE = """    def is_overload(self, code: int, body: str) -> bool:
        if code == 429 or code == 503:
            return True
        return "rate limit" in body.lower() and len(body) < 400 and not body.startswith("<html")
"""


def member(name: str, body: str = "", base: str = "Fetcher") -> str:
    return f"\n\nclass {name}({base}):\n    def get(self, url: str) -> str:\n        return url + \"/{name}\"\n" + body


def stub(name: str) -> str:
    return f"\n\nclass {name}(Fetcher):\n    def get(self, url: str) -> str:\n        return \"canned\"\n"


def row_lines(h: families.Health) -> List[str]:
    return family_rows.text_of(family_rows.rows([h], families.Limits())).splitlines()


def measured(sources: Dict[str, str]) -> List[families.Health]:
    return [h for h in family_python_run.measure(sources) if families.measured(h, families.Limits())]


def only(sources: Dict[str, str]) -> families.Health:
    found = measured(sources)
    assert len(found) == 1, [h.family.root.id for h in found]
    return found[0]


def production(*names: str, body: str = "") -> str:
    return ABSTRACT + "".join(member(n, body) for n in names)


class FamiliesTest(unittest.TestCase):
    def test_a_family_of_distinct_members_scores_0_its_score_frozen_in_a_row(self):
        h = only({"bin/fetch.py": production("A", "B", "C", "D", "E")})
        self.assertEqual(h.score(), 0)
        self.assertIn(f"family\t{ROOT}\t0", row_lines(h))
        self.assertIn("limit\tfamily\t20", row_lines(h))

    def test_a_repeated_predicate_and_a_fake_copying_it_score_high_each_finding_named(self):
        h = only({"bin/fetch.py": production("A", "B", "C", "D", body=PREDICATE),
                  "bin/test_fetch.py": "from fetch import Fetcher\n" + member("Fake", PREDICATE)})
        self.assertEqual(len(h.clones), 1)
        self.assertEqual([c.name for c in h.concepts], ["isoverload"])
        self.assertEqual(len(h.drifting), 2)
        self.assertEqual(h.score(), 100)  # (3 x 2 + 2 x (1 + 1)) x 100 / max(5, 10)
        self.assertIn(f"family-drift\t{ROOT}\t2", row_lines(h))

    def test_a_family_doubled_with_the_same_mix_keeps_its_score(self):
        single = only({"bin/fetch.py": production(*[f"M{n}" for n in range(10)]) + member("X", PREDICATE)
                       + member("Y", PREDICATE)})
        double = only({"bin/fetch.py": production(*[f"M{n}" for n in range(20)]) + member("X", PREDICATE)
                       + member("Y", PREDICATE) + member("Z", PREDICATE.replace("400", "500").replace("503", "502"))
                       + member("W", PREDICATE.replace("400", "500").replace("503", "502"))})
        self.assertEqual(single.score(), 33)
        self.assertLessEqual(double.score(), single.score())

    def test_canned_stubs_are_scenario_data_never_judged(self):
        h = only({"bin/fetch.py": production("A"), "bin/test_fetch.py": "from fetch import Fetcher\n"
                  + "".join(stub(f"S{n}") for n in range(6))})
        self.assertEqual((len(h.family.members), h.judged, h.score()), (7, 1, 0))

    def test_a_stub_holding_a_branch_is_judged(self):
        branching = "\n\nclass S(Fetcher):\n    def get(self, url: str) -> str:\n        return \"a\" if url else \"b\"\n"
        h = only({"bin/fetch.py": production("A", "B", "C", "D"), "bin/test_fetch.py": "from fetch import Fetcher\n" + branching})
        self.assertEqual(h.judged, 5)

    def test_a_block_every_member_shares_that_holds_no_logic_is_no_clone(self):
        shape = "    def describe(self) -> dict:\n        return dict(name=\"fetcher\", kind=\"http\", retries=3, pacing=1, timeout=30, agent=\"core\")\n"
        h = only({"bin/fetch.py": production("A", "B", "C", "D", "E", body=shape)})
        self.assertEqual((h.clones, h.score()), ((), 0))

    def test_a_run_of_a_signature_after_the_last_token_of_a_line_holding_logic_is_no_clone(self):
        signature = ("    def record(self, alpha: str, beta: str, gamma: str, delta: str, epsilon: str, zeta: str) -> None:\n"
                     "        self.{store}(alpha + beta)\n")
        before = "    def over(self, count: int) -> bool:\n        return count {operator} self.limit\n"
        members = (member("A", before.format(operator=">") + signature.format(store="append"))
                   + member("B", before.format(operator="<") + signature.format(store="remove")))
        h = only({"bin/fetch.py": ABSTRACT + members + "".join(member(n) for n in "CDE")})
        self.assertEqual((h.clones, h.drifting, h.score()), ((), (), 0))

    def test_a_signature_run_that_goes_on_into_a_branch_is_a_clone(self):
        branching = ("    def record(self, alpha: str, beta: str, gamma: str, delta: str, epsilon: str, zeta: str) -> None:\n"
                     "        if alpha == beta:\n            self.{store}(alpha)\n")
        members = member("A", branching.format(store="append")) + member("B", branching.format(store="remove"))
        h = only({"bin/fetch.py": ABSTRACT + members + "".join(member(n) for n in "CDE")})
        self.assertEqual(len(h.clones), 1)

    def test_a_signature_run_that_starts_at_an_operator_or_a_ternary_if_is_a_clone(self):
        signature = ("    def record(self, alpha: str, beta: str, gamma: str, delta: str, epsilon: str, zeta: str) -> None:\n"
                     "        self.{store}(alpha)\n")
        for line in ("return {left} > self.limit", "return {left} if self.flag else self.limit"):
            first = "    def over(self, count: int):\n        " + line.format(left="count") + "\n"
            second = "    def over(self, amount: int):\n        " + line.format(left="amount") + "\n"
            members = (member("A", first + signature.format(store="append")) + member("B", second + signature.format(store="remove")))
            h = only({"bin/fetch.py": ABSTRACT + members + "".join(member(n) for n in "CDE")})
            self.assertEqual(len(h.clones), 1, line)

    def test_a_registry_is_no_family(self):
        rows = "".join(f"\n\nclass R{n}(Fetcher):\n    name = \"r{n}\"\n" for n in range(6))
        self.assertEqual(measured({"bin/fetch.py": ABSTRACT + rows}), [])

    def test_python_spells_an_abstraction_four_ways_and_a_concrete_base_is_none(self):
        protocol = "from typing import Protocol\n\n\nclass Fetcher(Protocol):\n    def get(self, url: str) -> str:\n        ...\n"
        raising = "class Fetcher:\n    def get(self, url: str) -> str:\n        raise NotImplementedError()\n"
        annotated = "import abc\n\n\nclass Fetcher(abc.ABC):\n    client: str\n"
        concrete = "class Fetcher:\n    def get(self, url: str) -> str:\n        return url\n"
        for root in (protocol, raising, annotated):
            self.assertEqual(len(measured({"bin/fetch.py": root + "".join(member(n) for n in "ABCDE")})), 1, root)
        self.assertEqual(measured({"bin/fetch.py": concrete + "".join(member(n) for n in "ABCDE")}), [])

    def test_a_final_abstraction_is_closed(self):
        closed = ABSTRACT.replace("class Fetcher(ABC)", "@final\nclass Fetcher(ABC)")
        self.assertEqual(measured({"bin/fetch.py": closed + "".join(member(n) for n in "ABCDE")}), [])

    def test_a_sub_abstraction_folds_into_the_topmost_family_as_a_base(self):
        sub = "\n\nclass Paced(Fetcher):\n    @abstractmethod\n    def pace(self) -> int:\n        ...\n"
        h = only({"bin/fetch.py": ABSTRACT + sub + "".join(member(n, base="Paced") for n in "ABCDE")})
        self.assertEqual((h.family.root.id, [b.name for b in h.family.bases]), (ROOT, ["Paced"]))

    def test_a_base_resolves_to_the_one_class_of_that_name_even_through_an_import_of_another_module(self):
        h = only({"bin/fetch.py": ABSTRACT, "bin/http_fetchers.py": "from fetch import Fetcher\n"
                  + "".join(member(n) for n in "ABCDE"),
                  "bin/other.py": "from elsewhere import Fetcher\n" + member("Z")})
        self.assertEqual(sorted(m.name for m in h.family.members), list("ABCDEZ"))  # the one `Fetcher` of the tree, as unscoped resolution reads it

    def test_helpers_of_one_name_whose_bodies_are_unlike_are_no_concept(self):
        unlike = "    def is_overload(self, values: list) -> int:\n        total = 0\n        for v in values:\n            total += v * 2\n        return total - len(values)\n"
        h = only({"bin/fetch.py": production("A", "B", "C", "D", body="") + member("E", PREDICATE) + member("F", unlike)})
        self.assertEqual(h.concepts, ())

    def test_a_method_the_family_declares_is_no_concept_however_alike(self):
        implemented = PREDICATE.replace("is_overload", "get")
        h = only({"bin/fetch.py": production("A", "B", "C") + "".join(f"\n\nclass {n}(Fetcher):\n" + implemented for n in "DE")})
        self.assertEqual((h.concepts, len(h.clones)), ((), 1))

    def test_one_member_set_under_two_roots_is_one_family(self):
        second = "\n\nclass Closer(ABC):\n    @abstractmethod\n    def close(self) -> None:\n        ...\n"
        members = "".join(f"\n\nclass {n}(Fetcher, Closer):\n    def get(self, url):\n        return url\n\n"
                          f"    def close(self):\n        return None\n" for n in "ABCDE")
        self.assertEqual(len(measured({"bin/fetch.py": ABSTRACT + second + members})), 1)

    def test_a_clone_between_members_of_two_families_is_counted_once(self):
        second = "\n\nclass Closer(ABC):\n    @abstractmethod\n    def close(self) -> None:\n        ...\n"
        both = "".join(f"\n\nclass {n}(Fetcher, Closer):\n    def get(self, url):\n        return url\n\n    def close(self):\n"
                       f"        return None\n" + PREDICATE for n in "AB")
        only_fetchers = "".join(member(n) for n in "CDE")
        only_closers = "".join(f"\n\nclass {n}(Closer):\n    def close(self):\n        return 1\n" for n in "FGH")
        found = measured({"bin/fetch.py": ABSTRACT + second + both + only_fetchers + only_closers})
        self.assertEqual(sum(len(h.clones) for h in found), 1)

    def test_a_member_method_past_a_limit_is_over_limit(self):
        long_body = "    def walk(self) -> int:\n" + "".join(f"        x{n} = {n}\n" for n in range(55)) + "        return 0\n"
        h = only({"bin/fetch.py": production("A", "B", "C", "D") + member("E", long_body)})
        self.assertEqual([over.what for _, over in h.over_limit], ["method-lines 57"])
        self.assertEqual(h.score(), 10)

    def test_three_members_sharing_a_clone_are_measured_and_three_alone_are_not(self):
        self.assertEqual(len(measured({"bin/fetch.py": production("A", "B", body=PREDICATE) + member("C")})), 1)
        self.assertEqual(measured({"bin/fetch.py": production("A", "B", "C")}), [])

    def test_a_decorator_skipping_the_forwarding_base_is_bypass_scored_as_a_share(self):
        forwarding = ("\n\nclass Forwarding(Fetcher):\n    def __init__(self, inner: Fetcher):\n        self.inner = inner\n\n"
                      "    @abstractmethod\n    def tag(self) -> str:\n        ...\n")
        wrapper = ("\n\nclass {0}({1}):\n    def __init__(self, inner: Fetcher):\n        self.inner = inner\n\n"
                   "    def get(self, url):\n        return self.inner.get(url)\n\n    def tag(self):\n        return \"{0}\"\n")
        h = only({"bin/fetch.py": ABSTRACT + forwarding + wrapper.format("Paced", "Forwarding")
                  + wrapper.format("Logged", "Fetcher") + "".join(member(n) for n in "ABC")})
        self.assertEqual(([m.name for m in h.bypassing], len(h.wrapping)), (["Logged"], 2))
        self.assertEqual(h.score(), 10)

    def test_helpers_of_one_name_each_alike_another_in_most_of_their_tokens_are_a_concept(self):
        variants = [PREDICATE.replace("400", str(n)) for n in (401, 402, 403)]
        h = only({"bin/fetch.py": production("D", "E") + member("A", variants[0]) + member("B", variants[1]) + member("C", variants[2])})
        self.assertEqual([c.name for c in h.concepts], ["isoverload"])

    def test_a_run_ending_where_an_operator_starts_is_no_clone_the_operator_being_after_it(self):
        signature = ("    def record(self, alpha: str, beta: str, gamma: str, delta: str, epsilon: str, zeta: str) -> None:\n"
                     "        self.store(alpha){operator}beta\n")
        members = member("A", signature.format(operator="+")) + member("B", signature.format(operator="-"))
        h = only({"bin/fetch.py": ABSTRACT + members + "".join(member(n) for n in "CDE")})
        self.assertEqual(h.clones, ())

    def test_a_negative_number_is_no_logic_so_a_stub_returning_one_stays_scenario_data(self):
        stub_of_minus_one = "\n\nclass Minus(Fetcher):\n    def get(self, url: str) -> str:\n        return -1\n"
        h = only({"bin/fetch.py": production("A"), "bin/test_fetch.py": "from fetch import Fetcher\n" + "".join(stub_of_minus_one.replace("Minus", f"M{n}") for n in range(6))})
        self.assertEqual((len(h.family.members), h.judged), (7, 1))

    def test_a_base_defined_twice_in_a_source_is_no_edge(self):
        twice = ABSTRACT + "\n\nif True:\n    class Fetcher(ABC):\n        @abstractmethod\n        def get(self, url: str) -> str:\n            ...\n"
        self.assertEqual(measured({"bin/fetch.py": twice + "".join(member(n) for n in "ABCDE")}), [])


class MergeTest(unittest.TestCase):
    def test_the_quality_rows_come_first_and_the_family_rows_follow_without_their_limits(self):
        h = only({"bin/fetch.py": production("A", "B", "C", "D", "E")})
        text, added = family_python_run.merged("limit\tfamily\t20\nfamily\tio.x.Sender\t3\n", [h])
        self.assertEqual((text, added), (f"limit\tfamily\t20\nfamily\tio.x.Sender\t3\nfamily\t{ROOT}\t0\n", 1))


if __name__ == "__main__":
    unittest.main()
