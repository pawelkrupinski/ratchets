"""THE CALLS A COVERAGE STATEMENT SITS IN (call_spans.py): which spans of a Scala source are a call `<receiver>.<name>(...)` of a set of
names, with the must-match and must-not-match cases of the `uncovered-ignored-calls` setting."""
from __future__ import annotations

import unittest
from typing import FrozenSet, Tuple

from ratchets import call_spans

LOGGING = frozenset({"trace", "debug", "info", "warn", "error"})


def span_of(source: str, piece: str, after: str = "") -> Tuple[int, int]:
    """The (start, end) of the first `piece` at or after `after` in `source`, as scalac counts it (UTF-16 units)."""
    start = source.index(piece, source.index(after) if after else 0)
    units = lambda text: len(text.encode("utf-16-le")) // 2
    return units(source[:start]), units(source[:start + len(piece)])


def holds(source: str, piece: str, after: str = "", names: FrozenSet[str] = LOGGING) -> bool:
    """`piece` of `source` lies inside a call of `names`."""
    return call_spans.inside(span_of(source, piece, after), call_spans.call_spans(call_spans.utf16_units(source), names))


class CallSpans(unittest.TestCase):
    def test_an_argument_of_a_logger_call_is_inside(self) -> None:
        for call in ('logger.warn(s"bad $x")', 'log.info(message)', 'this.logger.debug(message)', 'a.b.c.error(message)', 'logger . trace ( message )'):
            self.assertTrue(holds(f"def f() = {{ {call} }}", "message" if "message" in call else "$x"), call)

    def test_the_call_itself_is_inside(self) -> None:
        self.assertTrue(holds('def f() = logger.warn("a")', 'logger.warn("a")'))

    def test_a_multi_line_call_with_nested_parens_is_inside(self) -> None:
        source = 'logger.warn(\n  s"failed ${describe(a, (b, c))}",\n  failure(cause))\nafter(x)'
        self.assertTrue(holds(source, "failure(cause)"))
        self.assertTrue(holds(source, "describe(a, (b, c))"))

    def test_a_paren_in_a_string_char_or_comment_does_not_end_the_call(self) -> None:
        source = ('logger.info("a ) b", \')\', /* ) */ first(\n  // )\n  """triple ) " """, s"${nested("x)")}", tail)); outside(1)')
        for piece in ("first(", "tail"):
            self.assertTrue(holds(source, piece), piece)
        self.assertFalse(holds(source, "outside(1)"))

    def test_a_statement_after_the_closing_paren_is_not_inside(self) -> None:
        self.assertFalse(holds('logger.warn("a"); next(1)', "next(1)"))

    def test_a_statement_only_partly_inside_is_not(self) -> None:
        source = 'val r = compute(logger.warn("a"))'
        calls = call_spans.call_spans(source, LOGGING)
        self.assertEqual([(16, 32)], calls)
        self.assertTrue(call_spans.inside((16, 32), calls))
        self.assertFalse(call_spans.inside((15, 32), calls), "starts one before the receiver")
        self.assertFalse(call_spans.inside((16, 33), calls), "ends one past the closing paren")
        self.assertFalse(holds(source, 'compute(logger.warn("a"))'))

    def test_a_span_starting_before_the_receiver_is_not_inside(self) -> None:
        self.assertFalse(holds('val u = 1; logger.warn("a")', 'val u = 1; logger.warn("a")'))

    def test_methods_merely_named_alike_are_not_calls_of_the_set(self) -> None:
        for call in ('logger.warning(first(1))', 'logger.errorCount(first(1))', 'logger.isWarnEnabled(first(1))', 'logger.rewarn(first(1))'):
            self.assertFalse(holds(call, "first(1)"), call)

    def test_a_bare_function_without_a_receiver_is_not_a_call_of_the_set(self) -> None:
        self.assertFalse(holds("warn(first(1))", "first(1)"))
        self.assertFalse(holds("def f() = {\n  error(first(1))\n}", "first(1)"))

    def test_a_receiver_that_is_itself_a_call_is_not_matched_beyond_its_chain(self) -> None:
        self.assertFalse(holds("getLogger().warn(first(1))", "getLogger().warn(first(1))"))

    def test_other_calls_of_the_same_file_are_not_inside(self) -> None:
        source = 'compute(first(1)); logger.warn("a")'
        self.assertFalse(holds(source, "first(1)"))

    def test_the_names_are_the_setting(self) -> None:
        self.assertFalse(holds("logger.warn(first(1))", "first(1)", names=frozenset({"error"})))
        self.assertTrue(holds("metrics.count(first(1))", "first(1)", names=frozenset({"count"})))

    def test_offsets_count_utf16_units_not_characters_or_bytes(self) -> None:
        source = 'val s = "\U0001F600 é"; logger.warn(first(1)); later(2)'
        self.assertTrue(holds(source, "first(1)"))
        self.assertFalse(holds(source, "later(2)"))
        self.assertEqual(len(source) + 1, len(call_spans.utf16_units(source)))

    def test_an_unbalanced_source_finds_what_it_can(self) -> None:
        self.assertEqual([], call_spans.call_spans("logger.warn(first(1", LOGGING))


if __name__ == "__main__":
    unittest.main()
