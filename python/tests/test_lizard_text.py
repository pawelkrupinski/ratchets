"""The text handed to lizard (lizard_text.py): what is changed and what is left, and that the pinned lizard then reads the
functions as written (skipped where that lizard is not installed; CI installs it)."""
from __future__ import annotations

import importlib.util
import re
import unittest
from typing import List, Tuple

from ratchets import file_quality
from ratchets import lizard_text
from ratchets import quality_languages as ql

LIZARD = "1.26.1"
TOKEN = re.compile(r"//[^\n]*|/\*[\s\S]*?\*/|\"[^\"\n]*\"|->|::|\n|[ \t]+|\w+|.")


def readable(code: str, language: str = "kotlin") -> str:
    return lizard_text.readable(language, TOKEN.findall(code))


class ReadableTest(unittest.TestCase):
    def test_a_lambdas_arrow_and_a_function_types_are_blanked(self) -> None:
        self.assertEqual("l.map { x    x }", readable("l.map { x -> x }"))
        self.assertEqual("fun f(g: (Int)    Unit)", readable("fun f(g: (Int) -> Unit)"))

    def test_a_when_bodys_own_arrow_is_kept(self) -> None:
        for code in ("when { a -> b }", "when (x) { 1 -> b }", "when (val y = f(x)) {\n // c\n is A -> b\n }",
                     "when (x) { 1 -> { b } else -> c }"):
            self.assertEqual(code, readable(code), code)

    def test_an_arrow_below_a_when_body_is_not_the_whens(self) -> None:
        self.assertEqual("when (x) { 1 -> l.map { y    y } }", readable("when (x) { 1 -> l.map { y -> y } }"))
        self.assertEqual("when (x) { is List<*> -> f(g as (Int)    Int) }",
                         readable("when (x) { is List<*> -> f(g as (Int) -> Int) }"))

    def test_when_as_a_member_opens_no_when_body(self) -> None:
        self.assertEqual("mock.when { x    x }", readable("mock.when { x -> x }"))

    def test_what_follows_a_comma_and_would_be_dropped_gets_a_name_to_drop(self) -> None:
        self.assertEqual("g(a, _ { x })", readable("g(a, { x })"))
        self.assertEqual("listOf(a,\n // last\n _ })", readable("listOf(a,\n // last\n })"))
        self.assertEqual("g(a, _ when (x) { 1, _ -> 2 })", readable("g(a, when (x) { 1, -> 2 })"))
        self.assertEqual("g(a, _ { x })", readable("g(a, { x })", "swift"))

    def test_an_extension_functions_receiver_is_blanked_and_a_members_dot_is_not(self) -> None:
        self.assertEqual("fun        shout() = a.b", readable("fun String.shout() = a.b"))
        self.assertEqual("fun " + " " * len("<T> List<T>?.") + "second(x: a.B)", readable("fun <T> List<T>?.second(x: a.B)"))
        for code in ("fun f(a: b.C) { d.e() }", "fun interface K { fun g(x: a.B) }"):
            self.assertEqual(code, readable(code), code)

    def test_a_backticked_name_of_several_words_becomes_one(self) -> None:
        self.assertEqual("fun `a_b__c_`() { x(\"a b\") }", readable("fun `a b (c)`() { x(\"a b\") }"))
        self.assertEqual("val `a b` = 1", readable("val `a b` = 1"))

    def test_a_kotlin_import_line_is_blanked(self) -> None:
        self.assertEqual(" " * len("import a.b.get") + "\nval x = 1", readable("import a.b.get\nval x = 1"))

    def test_a_comma_before_anything_else_and_swifts_arrows_are_left(self) -> None:
        for code in ("g(a, b, [c])", "func f(g: (Int) -> Int, when: Int) -> Int { 0 }"):
            self.assertEqual(code, readable(code, "swift"), code)
        self.assertEqual("g(a, b, \"{\")", readable("g(a, b, \"{\")"))


def lizard_installed() -> bool:
    if importlib.util.find_spec("lizard") is None:
        return False
    import lizard  # type: ignore[import-not-found, unused-ignore]
    return str(lizard.version) == LIZARD  # type: ignore[attr-defined, unused-ignore, unknownMemberType]


AFTER = "\nfun after() {\n    work()\n}\n"
KOTLIN = {
    "a lambda with a parameter": "fun f() {\n    l.collect { x ->\n        if (x) return@collect\n        g(x)\n    }\n}\n",
    "a function type before a brace": "fun f(done: () -> Unit) {\n}\nclass S(val on: (String) -> Unit)\n\nenum class T(val k: K) {\n"
                                      "    A(K(1)),\n    B(K.D),\n}\n",
    "a closure after a comma": "fun f() {\n    g(a, { x })\n    if (b) h()\n}\n",
    "an extension function": "private fun String?.orDash(): String {\n    return this ?: \"-\"\n}\n",
    "an extension of a generic type": "fun <T> List<T>.second(): T {\n    if (size > 1) return this[1]\n    return this[0]\n}\n",
    "a backticked name": "fun `a long name, with (parens)`() {\n    work()\n}\n",
    "an imported accessor name": "import a.b.get\n\nclass S {\n    val x = 1\n}\n",
    "a when after a comma": "fun f() {\n    g(a, when (x) {\n        1 -> 2\n        else -> 3\n    })\n}\n",
}


@unittest.skipUnless(lizard_installed(), f"lizard {LIZARD} is not installed")
class PinnedLizardTest(unittest.TestCase):
    def functions(self, path: str, code: str) -> List[Tuple[str, float]]:
        row = ql.language_row("swift" if path.endswith("swift") else "kotlin", "")
        rows = ql.mobile_rows(row, file_quality.installed_lizard(LIZARD), {path: code})
        return [(key.split(":", 1)[1], value) for kind, key, value in rows if kind == "method-lines"]

    def test_every_kotlin_function_is_read_as_written(self) -> None:
        expected = {"a lambda with a parameter": [("f", 6), ("after", 3)],
                    "a function type before a brace": [("f", 2), ("after", 3)],
                    "a closure after a comma": [("f", 4), ("after", 3)],
                    "an extension function": [("orDash", 3), ("after", 3)],
                    "an extension of a generic type": [("second", 4), ("after", 3)],
                    "a backticked name": [("`a_long_name__with__parens_`", 3), ("after", 3)],
                    "an imported accessor name": [("after", 3)],
                    "a when after a comma": [("f", 6), ("after", 3)]}
        for name, code in KOTLIN.items():
            self.assertEqual(expected[name], self.functions("a.kt", code + AFTER), name)

    def test_a_swift_closure_after_a_comma_ends_no_function(self) -> None:
        code = "func f() {\n    g(a, { x })\n    if b { h() }\n}\n"
        self.assertEqual([("f", 4)], self.functions("a.swift", code))

    def test_a_whens_branches_and_a_lambdas_are_still_counted(self) -> None:
        code = "fun f() {\n    l.map { x ->\n        when (x) {\n            1 -> a\n            2 -> b\n            else -> c\n        }\n    }\n}\n"
        rows = ql.mobile_rows(ql.language_row("kotlin", ""), file_quality.installed_lizard(LIZARD), {"a.kt": code})
        self.assertIn(("cyclomatic", "a.kt:f", 3), rows)


if __name__ == "__main__":
    unittest.main()
