"""THE SWIFT AND KOTLIN FRONT ENDS of the concept measure: what a function's shape keeps and drops (each rule with a pair
that must match and a twin that must not), which declarations are units, and what cannot be read."""
from __future__ import annotations

import unittest
from typing import List, Tuple

from ratchets import concept_groups
from ratchets import concept_kotlin
from ratchets import concept_swift
from ratchets.concept_units import Unit

SWIFT = """
struct Store {
    private func total(_ rows: [Row], limit: Int) -> Int {
        var sum = 0
        for row in rows where row.amount > 0 {
            if let tax = row.tax, sum < limit { sum += tax.value(at: "now") }
        }
        return sum
    }
}
"""
SWIFT_RENAMED = """
extension Ledger {
    @MainActor
    func owed(_ entries: Set<Entry>?, limit cap: Double) throws(LedgerError) -> Double? {
        var held: Double = 0
        for entry in entries where entry.amount > 1 {
            if let duty = entry.tax, held < cap { held += duty.value(at: "then") }
        }
        return held
    }
}
"""
KOTLIN = """
class Store {
    private fun total(rows: List<Row>, limit: Int): Int {
        var sum = 0
        for (row in rows) {
            if (row.amount > 0 && sum < limit) { sum += row.tax?.value(at = "now") ?: 0 }
        }
        return sum
    }
}
"""
KOTLIN_RENAMED = """
object Ledger {
    @JvmStatic
    suspend fun owed(entries: Map<String, Entry>, cap: Double): Double {
        var held: Double = 1.5
        for (entry in entries) {
            if (entry.amount > 2 && held < cap) { held += entry.tax?.value(at = "then") ?: 9 }
        }
        return held
    }
}
"""


def shape(front: "object", source: str) -> Tuple[str, ...]:
    [unit] = front.units("a", source)  # type: ignore[attr-defined]
    return unit.shape


def names(units: List[Unit]) -> List[str]:
    return [unit.name for unit in units]


class Shapes(unittest.TestCase):
    def same(self, front: "object", first: str, second: str) -> None:
        self.assertEqual(shape(front, first), shape(front, second))

    def differ(self, front: "object", first: str, second: str) -> None:
        self.assertNotEqual(shape(front, first), shape(front, second))

    def test_a_renamed_swift_copy_has_one_shape(self) -> None:
        self.same(concept_swift, SWIFT, SWIFT_RENAMED)
        self.differ(concept_swift, SWIFT, SWIFT_RENAMED.replace("duty.value", "duty.price"))  # a member is the concept

    def test_a_renamed_kotlin_copy_has_one_shape(self) -> None:
        self.same(concept_kotlin, KOTLIN, KOTLIN_RENAMED)
        self.differ(concept_kotlin, KOTLIN, KOTLIN_RENAMED.replace("tax?.value", "tax?.price"))

    def test_free_names_and_argument_labels_stay(self) -> None:
        for front, source in ((concept_swift, "func f(a: Int) { g(at: a)\n h(a) }"),
                              (concept_kotlin, "fun f(a: Int) { g(at = a)\n h(a) }")):
            self.differ(front, source, source.replace("at", "by"))
            self.differ(front, source, source.replace("h(a)", "k(a)"))

    def test_kotlin_named_arguments_are_ordered_and_positional_ones_are_not(self) -> None:
        self.same(concept_kotlin, "fun f() { g(a = 1, b = x)\n h() }", "fun f() { g(b = x, a = 1)\n h() }")
        self.differ(concept_kotlin, "fun f() { g(y, x)\n h() }", "fun f() { g(x, y)\n h() }")

    def test_swift_patterns_and_closure_parameters_are_bound(self) -> None:
        first = """func f(result: R) {
            switch result { case .success(let value): use(value)
                            case let .failure(error): log(error) }
            rows.map { [weak self] row, index in row.id + index }
            do { try run() } catch let problem { log(problem) }
        }"""
        renamed = (first.replace("value", "v").replace("error", "e").replace("row,", "r,").replace("row.id", "r.id")
                   .replace("index", "i").replace("problem", "p").replace("result", "outcome"))
        self.same(concept_swift, first, renamed)
        self.assertNotIn("value", shape(concept_swift, first))
        self.assertNotIn("row", shape(concept_swift, first))

    def test_kotlin_destructuring_lambda_parameters_it_and_catch_are_bound(self) -> None:
        first = """fun f(map: M) {
            val (key, value) = map.first()
            rows.map { row, index -> row.id + index + key + value }
            rows.filter { it.ok }
            try { run() } catch (problem: IOException) { log(problem) }
        }"""
        renamed = (first.replace("key", "k").replace("value", "v").replace("row,", "r,").replace("row.id", "r.id")
                   .replace("index", "i").replace("problem", "p").replace("map: M", "held: M").replace("map.first", "held.first"))
        self.same(concept_kotlin, first, renamed)
        self.assertNotIn("it", shape(concept_kotlin, first))
        self.assertIn("IOException", shape(concept_kotlin, first))

    def test_a_when_arm_is_no_closure_parameter(self) -> None:
        self.assertIn("ready", shape(concept_kotlin, "fun f(a: A) { when (a) { ready -> go()\n else -> stop() } }"))

    def test_types_generics_casts_and_modifiers_are_left_out(self) -> None:
        self.same(concept_kotlin, "fun f(a: A) { val x: Map<String, List<Int>>? = a as? Map<*, *> ?: make<Int>()\n use(x) }",
                  "private inline fun f(a: B) { val x = a as? Other ?: make<Long>()\n use(x) }")
        self.same(concept_swift, "func f(a: A) { let x: [String: Int]? = a as? [Int] ?? make()\n use(x) }",
                  "public func f(a: some B) async throws -> C { let x = a as? Other<D> ?? make()\n use(x) }")
        self.assertIn("<", shape(concept_kotlin, "fun f(a: Int, b: Int) { if (a<b) { go(a) }\n stop(b > 1) }"))

    def test_a_modifiers_word_naming_a_function_stays(self) -> None:
        self.assertEqual(("open", "Call", "$0", "x", "Call"), shape(concept_kotlin, "fun f(a: A) { open(a)\n x() }"))
        self.same(concept_swift, "func f() { let x = 1\n use(x) }", "func f() { fileprivate(set) weak var x = 1\n use(x) }"
                  .replace("var", "let"))

    def test_literals_are_their_kind_and_strings_carry_their_interpolations(self) -> None:
        [kotlin] = concept_kotlin.units("a", 'fun f(a: A) { g("x ${a.name} $a", 2, true, null, \'c\')\n h("""{"q":"$a"}"""") }')
        self.assertEqual(("<str>", "{", "$0", ".name", "{", "$0", "<num>", "<bool>", "<null>", "<str>", "h", "Call", "<str>", "{",
                          "$0"), kotlin.shape[2:])
        [swift] = concept_swift.units("a", 'func f(a: A) { g("x \\(a.name)", nil)\n h(#"raw " \\(a) "#) }')
        self.assertEqual(("g", "Call", "<str>", "{", "$0", ".name", "<null>", "h", "Call", "<str>"), swift.shape)

    def test_comments_and_directives_are_nothing(self) -> None:
        self.same(concept_swift, "func f() { a()\n b() }",
                  "func f() { /* outer /* nested */ } */ a() // }\n#if DEBUG\n b()\n#endif\n}")

    def test_calls_and_indexes_are_told_from_lists_and_grouping(self) -> None:
        self.assertEqual(("let", "$0", "=", "List", "<num>", "let", "$1", "=", "$0", "Index", "<num>", "g", "Call", "a", "+", "b"),
                         shape(concept_swift, "func f() { let x = [1]\n let y = x[0]\n g((a + b)) }"))


class Units(unittest.TestCase):
    def test_swift_functions_initialisers_and_computed_properties_are_units(self) -> None:
        source = """
        protocol P { func asked()
            var size: Int { get } }
        final class A<T>: B where T: C {
            var held: Int = 0
            var body: some View { List { Row() } }
            init?(a: Int) { guard a > 0 else { return nil } }
            deinit { stop(now: true)\n stop(now: false) }
            subscript(i: Int) -> T { items[i + 1] }
            static func make() -> A { func inner() { go(1)\n go(2) }
                inner(); return A() }
        }
        """
        units = concept_swift.units("a", source)
        self.assertEqual(["A.body", "A.init", "A.deinit", "A.subscript", "A.make", "A.make.inner"], names(units))
        self.assertEqual({"A.body"}, {f.name for f in concept_swift.functions("a", source) if f.layout})

    def test_kotlin_functions_expression_bodies_and_accessors_are_units(self) -> None:
        source = """
        interface P { fun asked(a: Int): Int
            fun other() }
        class A(val x: Int) : B(x), C {
            init { check(x > 0) }
            constructor(a: String) : this(a.length) { log(a)\n log(x) }
            val size: Int
                get() = rows.size + 1
            fun <T> List<T>.total(): Int =
                sumOf { it.size }
                    .coerceAtLeast(0)
            companion object {
                @Composable
                fun Screen(x: Int) { Column { Text(x) } }
            }
        }
        """
        units = concept_kotlin.units("a", source)
        self.assertEqual(["A.init", "A.constructor", "A.size.get", "A.total", "A.Screen"], names(units))
        self.assertIn(".coerceAtLeast", units[3].shape)
        self.assertEqual({"A.Screen"}, {f.name for f in concept_kotlin.functions("a", source) if f.layout})

    def test_wiring_is_no_unit_and_a_closure_holding_call_is_one(self) -> None:
        swift = """struct A {
            init(a: Int) { self.a = a\n self.b = make(a) }
            func load() async { await store.load(id: 1) }
            func view() -> some View { Column { Text(title) } }
            func sized() { self.a = a + 1 }
        }"""
        self.assertEqual(["A.view", "A.sized"], names(concept_swift.units("a", swift)))
        kotlin = "class A {\n fun load() = store.load(1)\n fun view() { Column { Text(title) } }\n }"
        self.assertEqual(["A.view"], names(concept_kotlin.units("a", kotlin)))

    def test_statements_are_counted_by_line_and_semicolon_nested_ones_included(self) -> None:
        [unit] = concept_swift.units("a", "func f() {\n if a &&\n b {\n c(); d() }\n e\n .f()\n }")
        self.assertEqual(4, unit.statements)
        self.assertTrue(unit.logic)
        [plain] = concept_swift.units("a", "func f() { a()\n b() }")
        self.assertFalse(plain.logic)

    def test_a_renamed_copy_is_one_group_and_another_layout_is_not(self) -> None:
        view = """fun Pill(m: M) {
            Box(m.size, color = Color.Red, corner = 4, label = "IMDb", onClick = { open(m.url) })
            Text(m.value, size = 12, weight = Bold, line = 1, color = Color.White)
            Spacer(width = 8, height = 2, color = Color.Black, corner = 1)
        }"""
        again = view.replace("Pill(m", "Badge(n").replace("m.", "n.").replace('"IMDb"', '"FW"')
        found = concept_groups.groups(concept_kotlin.units("a.kt", view) + concept_kotlin.units("b.kt", again))
        self.assertEqual([("a.kt", "b.kt")], [group.files for group in found])
        other = (again.replace("size", "width").replace("color", "tint").replace("corner", "radius")
                 .replace("weight", "style").replace("Text", "Label"))  # another composable, other members and labels
        self.assertEqual([], concept_groups.groups(concept_kotlin.units("a.kt", view) + concept_kotlin.units("b.kt", other)))

    def test_a_source_that_cannot_be_read_is_no_verdict_naming_it(self) -> None:
        for front, source in ((concept_swift, "func f() { a(]\n}"), (concept_swift, "func f() {"), (concept_kotlin, 'val a = "x'),
                              (concept_kotlin, "/* never closed"), (concept_kotlin, "fun f() = " + "a(" * 5000 + ")" * 5000)):
            with self.assertRaisesRegex(ValueError, "^held.x: could not read its concept units"):
                front.units("held.x", source)


if __name__ == "__main__":
    unittest.main()
