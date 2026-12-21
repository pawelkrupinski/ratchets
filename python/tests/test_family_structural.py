"""The family measure over Python, STRUCTURAL dialect (family_python.STRUCTURAL: a Protocol implemented unnamed where its source is
seen, every def a helper, lines): per case a CLEAN family (distinct members) scores low and is a frozen row, a MESSY one (a logic
helper copied across members, a fake copying it) scores high with its smell rows; the negative pairs -- a canned-answer stub is
no smell while a fake copying the real logic is drift, a shared constructor header is no clone while a shared branch is; and how
a Python Protocol is reached (named, or implemented structurally in a source that sees it)."""
from __future__ import annotations

import ast
import unittest
from typing import Dict, List, Mapping, Set

from ratchets import families, family_python, family_python_run, family_rows

LIMITS = {"cognitive": 10.0, "cyclomatic": 10.0, "method-lines": 50.0}
PORT = '''from typing import Protocol


class Fetch(Protocol):
    def fetch(self, url: str) -> str: ...
'''
OVERLOAD = '''
    def is_overload(self, status: int, body: str) -> bool:
        if status == 429 or status == 503:
            return True
        return "rate limit" in body.lower() and len(body) < 4096 and not body.startswith("<")
'''


def member(name: str, body: str, extra: str = "", base: str = "Fetch") -> str:
    return f"\n\nclass {name}({base}):{extra}\n    def fetch(self, url: str) -> str:\n        {body}\n"


def measured(sources: Mapping[str, str], edges: Mapping[str, Set[str]]) -> List[families.Health]:
    members = [family_python.Source(p, text, ast.parse(text), not p.endswith("_test.py"), set()) for p, text in sources.items()]
    return family_python.measure(members, edges, LIMITS, family_python.STRUCTURAL)


def only(healths: List[families.Health]) -> families.Health:
    assert len(healths) == 1, [h.family.root.id for h in healths]
    return healths[0]


IMPORTS = "from lib.port import Fetch\n"
SEES = {"lib/impls.py": {"lib/port.py"}, "lib/impls_test.py": {"lib/port.py"}}
DISTINCT = ["return url", "return url.upper()", "return url[::-1] if url else ''", "return str(len(url) * 2)",
            "return url.strip() + '/' if url.endswith('x') else url"]


class PythonFamiliesTest(unittest.TestCase):
    def test_a_clean_family_of_distinct_members_scores_low_and_is_still_a_frozen_row(self) -> None:
        impls = IMPORTS + "".join(member(f"Impl{n}", body) for n, body in enumerate(DISTINCT))
        h = only(measured({"lib/port.py": PORT, "lib/impls.py": impls}, SEES))
        self.assertEqual(("lib/port.py:Fetch", 5, 0), (h.family.root.id, h.members, h.score()))
        self.assertEqual([("limit", "family", 20.0)], family_rows.rows([h], families.Limits())[:1])
        # every measured family is a row, its score alone while no smell component has a value (2026-12-15: all frozen)
        self.assertEqual([("family", "lib/port.py:Fetch", 0.0)], family_rows.rows([h], families.Limits())[6:])
        self.assertEqual([("family", "lib/port.py:Fetch", 0.0)], family_rows.held([h], families.Limits(), ""))

    def test_a_messy_family_copying_a_logic_helper_and_a_fake_copying_it_scores_high(self) -> None:
        impls = IMPORTS + "".join(member(f"Impl{n}", body, OVERLOAD) for n, body in enumerate(DISTINCT))
        fake = IMPORTS + member("FakeFetch", "return 'fake' if url else ''", OVERLOAD) + member("Canned", "return 'ok'")
        h = only(measured({"lib/port.py": PORT, "lib/impls.py": impls, "lib/impls_test.py": fake}, SEES))
        components = dict(h.components())
        self.assertEqual((7, 6, 1), (h.members, h.judged, h.scenario))  # the canned stub is scenario data, not judged
        self.assertEqual((1, 1, 2), (components["family-clones"], components["family-concepts"], components["family-drift"]))
        self.assertEqual(100, h.score())  # 3 x 2 drift + 2 x (1 + 1) = 10 smell over max(6, 10) judged
        rows = family_rows.rows([h], families.Limits())
        self.assertIn(("family", "lib/port.py:Fetch", 100.0), rows)
        self.assertIn(("family-drift", "lib/port.py:Fetch", 2.0), rows)
        self.assertIn("fix first: FakeFetch", family_rows.past_lines([h], families.Limits())[0])
        explained = family_rows.explained([h], families.Limits())
        self.assertTrue(any(line.split("\t")[2] == "drift" for line in explained))

    def test_a_canned_stub_is_no_smell_while_a_fake_copying_the_logic_is_drift(self) -> None:
        impls = IMPORTS + "".join(member(f"Impl{n}", body, OVERLOAD if n < 1 else "") for n, body in enumerate(DISTINCT))
        canned = IMPORTS + member("Canned", "return 'ok'") + member("Raising", "raise NotImplementedError")
        copying = IMPORTS + member("FakeFetch", "return url", OVERLOAD)
        clean = only(measured({"lib/port.py": PORT, "lib/impls.py": impls, "lib/impls_test.py": canned}, SEES))
        drifting = only(measured({"lib/port.py": PORT, "lib/impls.py": impls, "lib/impls_test.py": copying}, SEES))
        self.assertEqual((0, 0), (clean.score(), len(clean.drifting)))
        self.assertEqual(1, len(drifting.clones))
        self.assertEqual(2, len(drifting.drifting))  # the clone and the concept, each a fake re-implementing Impl0's
        self.assertGreater(drifting.score(), 20)

    def test_a_shared_constructor_header_is_no_clone_while_a_shared_branch_is(self) -> None:
        header = ("\n    def __init__(self, base: str, timeout: int, retries: int, agent: str) -> None:\n"
                  "        self.base = base\n        self.timeout = timeout\n        self.retries = retries\n"
                  "        self.agent = agent\n        self.opened = []\n        self.closed = []\n")
        plain = IMPORTS + "".join(member(f"Impl{n}", body, header) for n, body in enumerate(DISTINCT))
        branching = IMPORTS + "".join(member(f"Impl{n}", body, OVERLOAD) for n, body in enumerate(DISTINCT[:3]))
        self.assertEqual(0, len(only(measured({"lib/port.py": PORT, "lib/impls.py": plain}, SEES)).clones))
        # three members sharing a logic clone are measured (family-min-cloned) and past the limit
        h = only(measured({"lib/port.py": PORT, "lib/impls.py": branching}, SEES))
        self.assertTrue(families.measured(h, families.Limits()))
        self.assertEqual(1, len(h.clones))

    def test_a_protocol_is_reached_by_name_or_structurally_only_where_its_source_is_seen(self) -> None:
        unnamed = IMPORTS + "".join(member(f"Impl{n}", body, base="object") for n, body in enumerate(DISTINCT))
        seen = only(measured({"lib/port.py": PORT, "lib/impls.py": unnamed}, SEES))
        unseen = only(measured({"lib/port.py": PORT, "lib/impls.py": unnamed}, {}))
        self.assertEqual((5, 0), (seen.members, unseen.members))

    def test_a_protocol_in_the_shared_library_directory_is_seen_by_the_classes_importing_it_by_its_dotted_name(self) -> None:
        unnamed = "from mongo.port import Fetch\n" + "".join(member(f"Impl{n}", body, base="object") for n, body in enumerate(DISTINCT))
        sources = {"shared/mongo/port.py": PORT, "tools/impls.py": unnamed}
        for library, expected in (("shared", 5), ("", 0)):
            found = family_python_run.measure(sources, family_python.STRUCTURAL, library)
            self.assertEqual(expected, only(found).members, library)

    def test_an_abc_s_abstract_methods_make_it_a_root_and_a_sub_abstraction_folds_into_it(self) -> None:
        abc = ("from abc import ABC, abstractmethod\n\n\nclass Store(ABC):\n    @abstractmethod\n"
               "    def get(self, key: str) -> str: ...\n\n\nclass Cached(Store, ABC):\n    @abstractmethod\n"
               "    def drop(self) -> None: ...\n")
        impls = "".join(f"\n\nclass S{n}(Cached):\n    def get(self, key: str) -> str:\n        return key * {n}\n"
                        "    def drop(self) -> None:\n        pass\n" for n in range(5))
        h = only(measured({"lib/store.py": abc + impls}, {}))
        self.assertEqual(("lib/store.py:Store", ["lib/store.py:Cached"], 5),
                         (h.family.root.id, [b.id for b in h.family.bases], h.members))

    def test_a_kept_family_s_rows_are_left_to_its_table(self) -> None:
        table = "family\tlib/port.py:Fetch\t2026-12-15\tport kept: its five members copy one overload classifier on purpose\t100\n"
        rows = [("limit", "family", 20.0), ("family", "lib/port.py:Fetch", 100.0), ("family-clones", "lib/port.py:Fetch", 1.0),
                ("family", "lib/other.py:Other", 30.0)]
        self.assertEqual([("limit", "family", 20.0), ("family", "lib/other.py:Other", 30.0)], family_rows.left_to_table(rows, table))
        self.assertEqual(("py", "js"), (family_rows.language_of("lib/port.py:Fetch"), family_rows.language_of("src/a.ts:Api")))

    def test_a_negative_number_is_logic_here_so_a_stub_returning_one_is_judged(self) -> None:
        impls = IMPORTS + "".join(member(f"Impl{n}", body) for n, body in enumerate(DISTINCT))
        minus = IMPORTS + member("Minus", "return -1")
        h = only(measured({"lib/port.py": PORT, "lib/impls.py": impls, "lib/impls_test.py": minus}, SEES))
        self.assertEqual((6, 6), (h.members, h.judged))


if __name__ == "__main__":
    unittest.main()
