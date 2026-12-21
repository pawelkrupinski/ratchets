"""The 14 rules of the one Python family rule set, each pinned by a case that reads differently when the rule flips (the unification
of the SPELLED and STRUCTURAL dialects, 2026-12-21). Each test names its rule; the rule's value is the one asserted."""
from __future__ import annotations

import ast
import inspect
import unittest
from typing import Dict, Mapping, Set

from ratchets import families, family_python
from ratchets.families import TypeDef

LIMITS = {"cognitive": 10.0, "cyclomatic": 10.0, "method-lines": 50.0}
NONE: Mapping[str, Set[str]] = {}


def types(sources: Mapping[str, str], edges: Mapping[str, Set[str]] = NONE, limits: Mapping[str, float] = LIMITS) -> Dict[str, TypeDef]:
    """The classes of the sources by qualified name (the part of their id after the path)."""
    members = [family_python.Source(p, text, ast.parse(text), True, set()) for p, text in sources.items()]
    return {t.id.split(":", 1)[1]: t for t in family_python.types_of(members, edges, limits)}


def one(source: str, name: str, limits: Mapping[str, float] = LIMITS) -> TypeDef:
    return types({"lib/a.py": source}, NONE, limits)[name]


PORT = "from typing import Protocol\n\n\nclass Port(Protocol):\n    def get(self) -> int: ...\n"


class RulesTest(unittest.TestCase):
    def test_1_a_class_defining_every_def_of_a_visible_protocol_implements_it_unnamed(self) -> None:
        found = types({"lib/port.py": PORT, "lib/impl.py": "class Impl:\n    def get(self) -> int:\n        return 1\n"},
                      {"lib/impl.py": {"lib/port.py"}})
        self.assertEqual(("lib/port.py:Port",), found["Impl"].parents)
        self.assertEqual(1, found["Port"].abstract_members)  # a Protocol's every def is an abstract member

    def test_2_a_body_of_dots_or_not_implemented_and_a_valueless_annotation_are_abstract_members(self) -> None:
        self.assertEqual(2, one("class Base:\n    def a(self): ...\n\n    def b(self):\n        raise NotImplementedError()\n", "Base").abstract_members)
        self.assertEqual(1, one("from abc import ABC\n\n\nclass Base(ABC):\n    client: str\n", "Base").abstract_members)

    def test_3_final_enum_namedtuple_and_typeddict_are_no_root_while_a_plain_class_is_open(self) -> None:
        source = ("from enum import Enum\nfrom typing import NamedTuple, TypedDict, final\n\n\n@final\nclass F:\n    pass\n\n\n"
                  "class E(Enum):\n    A = 1\n\n\nclass N(NamedTuple):\n    a: int\n\n\nclass T(TypedDict):\n    a: int\n\n\nclass P:\n    pass\n")
        found = types({"lib/a.py": source})
        self.assertEqual({"F": False, "E": False, "N": False, "T": False, "P": True}, {n: t.open for n, t in found.items()})

    def test_4_a_dunder_is_no_helper(self) -> None:
        built = one("class A:\n    def __init__(self) -> None:\n        self.a = 1\n\n    def __repr__(self) -> str:\n        return 'a'\n\n    def run(self) -> int:\n        return 1\n", "A")
        self.assertEqual(["run"], [h.name for h in built.helpers])

    def test_5_a_helper_s_tokens_begin_after_its_docstring(self) -> None:
        built = one('class A:\n    def run(self) -> int:\n        """Runs the thing."""\n        return 1\n', "A")
        self.assertEqual(("return", "1"), built.helpers[0].tokens)

    def test_6_logic_is_located_by_token_column(self) -> None:
        built = one("class A:\n    def run(self, a: int, b: int) -> bool:\n        return a > b\n", "A")
        self.assertEqual(((3, 17),), built.logic_places)

    def test_7_an_annotation_s_operator_is_no_logic(self) -> None:
        built = one("class A:\n    def run(self, a: int | None) -> int | None:\n        return a\n", "A")
        self.assertEqual((), built.logic_lines)

    def test_8_a_plain_unary_operator_is_no_logic_but_not_is(self) -> None:
        self.assertEqual((), one("class A:\n    def run(self) -> int:\n        return -1\n", "A").logic_lines)
        self.assertEqual((3,), one("class A:\n    def run(self, a: bool) -> bool:\n        return not a\n", "A").logic_lines)

    def test_9_a_def_nested_in_a_method_past_a_limit_is_the_class_s_finding(self) -> None:
        source = ("class A:\n    def run(self, a: int) -> int:\n        def inner(b: int) -> int:\n            if b > 1:\n                return 1\n"
                  "            return 0\n\n        return inner(a)\n")
        built = one(source, "A", {"cognitive": 100.0, "cyclomatic": 1.0, "method-lines": 100.0})
        self.assertEqual(["run.inner"], [o.name for o in built.over_limit])

    def test_10_a_class_in_a_function_is_qualified_through_it(self) -> None:
        found = types({"lib/a.py": "def outer():\n    class Local:\n        pass\n\n    return Local\n"})
        self.assertEqual(["outer.Local"], list(found))

    def test_11_every_annotated_field_wraps_and_every_name_of_its_annotation(self) -> None:
        built = one("class A:\n    store: Optional[Store]\n    other: Dict[str, Cache]\n", "A")
        self.assertEqual(["Optional", "Store", "Dict", "str", "Cache"], list(built.written_wraps))

    def test_12_a_base_resolves_by_the_import_graph_when_a_file_stem_is_not_unique(self) -> None:
        base = "class Base:\n    def run(self) -> int:\n        return 1\n"
        found = types({"a/tool.py": base, "b/tool.py": base, "c/user.py": "from tool import Base\n\n\nclass Child(Base):\n    pass\n"},
                      {"c/user.py": {"a/tool.py"}})
        self.assertEqual(("a/tool.py:Base",), found["Child"].parents)

    def test_13_a_harness_is_test_code_with_test_files(self) -> None:
        self.assertEqual([False, False, False, True], [family_python.is_production(p) for p in
                         ("bin/x_harness.py", "bin/x_test.py", "tests/test_x.py", "bin/x.py")])

    def test_14_a_clone_group_counts_in_one_family_only(self) -> None:
        self.assertEqual(families.Rules(), inspect.signature(family_python.measure).parameters["rules"].default)  # the measure takes the library default
        self.assertTrue(families.Rules().one_family_per_clone)  # test_a_clone_between_members_of_two_families_is_counted_once


if __name__ == "__main__":
    unittest.main()
