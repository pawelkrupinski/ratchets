"""The measure cache: a file measured once is read, never measured again by another process under the same library; off by
default; keyed by the library's own code; and the measures that use it answer the same with it or without."""
from __future__ import annotations

import ast
import unittest
from typing import Dict, List
from unittest import mock

from ratchets import design_measure, measure_cache, nosync_measure, python_facts
from ratchets.seams.tool_files import Files

CACHE = "/cache"
PACKAGE = "/library/ratchets"
SOURCES = {"a.py": "import b\n\ndef f():\n    return b.g()\n", "b.py": "def g():\n    return 1\n"}
JVM = {"A.scala": "object A { def f = this.synchronized { 1 } }\n", "B.scala": "object B { val s = \"synchronized\" }\n"}


def cache_over(files: Files, directory: str = CACHE) -> measure_cache.MeasureCache:
    files.write_text(f"{PACKAGE}/m.py", "x = 1\n")
    return measure_cache.MeasureCache(files, directory, PACKAGE)


class RecallTest(unittest.TestCase):
    def setUp(self) -> None:
        self.files = Files.in_memory()
        self.calls: List[str] = []

    def measure(self, answer: object):
        def measured() -> object:
            self.calls.append("measured")
            return answer
        return measured

    def test_a_second_recall_of_the_same_key_reads_the_first_answer(self) -> None:
        cache = cache_over(self.files)
        first = cache.recall("ns", ("k",), self.measure({"rows": [1, 2]}))
        second = cache.recall("ns", ("k",), self.measure("never"))
        self.assertEqual(({"rows": [1, 2]}, {"rows": [1, 2]}, 1), (first, second, len(self.calls)))

    def test_another_process_over_the_same_directory_reads_it_too(self) -> None:
        cache_over(self.files).recall("ns", ("k",), self.measure(5))
        self.assertEqual(5, cache_over(self.files).recall("ns", ("k",), self.measure("never")))
        self.assertEqual(1, len(self.calls))

    def test_a_different_key_or_namespace_is_measured(self) -> None:
        cache = cache_over(self.files)
        cache.recall("ns", ("k",), self.measure(1))
        cache.recall("ns", ("other",), self.measure(2))
        cache.recall("other", ("k",), self.measure(3))
        self.assertEqual(3, len(self.calls))

    def test_key_parts_do_not_run_together(self) -> None:
        cache = cache_over(self.files)
        cache.recall("ns", ("ab", "c"), self.measure(1))
        self.assertEqual(2, cache.recall("ns", ("a", "bc"), self.measure(2)))

    def test_no_directory_measures_every_time(self) -> None:
        cache = measure_cache.MeasureCache(self.files, None, PACKAGE)
        cache.recall("ns", ("k",), self.measure(1))
        cache.recall("ns", ("k",), self.measure(1))
        self.assertEqual((2, []), (len(self.calls), self.files.list("/") if self.files.exists("/cache") else []))

    def test_the_environment_names_the_directory(self) -> None:
        self.assertIsNone(measure_cache.MeasureCache.of({}, self.files).directory)
        self.assertEqual(CACHE, measure_cache.MeasureCache.of({measure_cache.ENVIRONMENT: CACHE}, self.files).directory)

    def test_a_changed_library_never_reads_what_the_old_one_kept(self) -> None:
        cache_over(self.files).recall("ns", ("k",), self.measure(1))
        self.files.write_text(f"{PACKAGE}/m.py", "x = 2\n")
        self.assertEqual(2, measure_cache.MeasureCache(self.files, CACHE, PACKAGE).recall("ns", ("k",), self.measure(2)))
        self.assertEqual(2, len(self.calls))

    def test_an_entry_that_cannot_be_read_back_is_measured_again(self) -> None:
        cache = cache_over(self.files)
        cache.recall("ns", ("k",), self.measure(1))
        for name in self.files.list(CACHE):
            self.files.write_bytes(f"{CACHE}/{name}", b"not a pickle")
        self.assertEqual(7, cache.recall("ns", ("k",), self.measure(7)))
        self.assertEqual(7, cache.recall("ns", ("k",), self.measure("never")))


class MeasuresUseItTest(unittest.TestCase):
    def trees(self) -> Dict[str, ast.AST]:
        return {path: ast.parse(text, filename=path) for path, text in SOURCES.items()}

    def test_modules_are_the_same_with_the_cache_and_without_and_a_hit_measures_nothing(self) -> None:
        files = Files.in_memory()
        cache = cache_over(files)
        plain = design_measure.modules_of(self.trees(), {"a.py"}, "")
        cold = design_measure.modules_of(self.trees(), {"a.py"}, "", SOURCES, cache)
        with mock.patch.object(python_facts, "module", side_effect=AssertionError("measured again")):
            warm = design_measure.modules_of(self.trees(), {"a.py"}, "", SOURCES, cache)
        self.assertEqual((plain, plain), (cold, warm))
        self.assertTrue(warm["a.py"].new and not warm["b.py"].new, "the added flag is the run's, not the cache's")

    def test_a_changed_text_or_import_set_is_measured(self) -> None:
        files = Files.in_memory()
        cache = cache_over(files)
        design_measure.modules_of(self.trees(), set(), "", SOURCES, cache)
        changed = {**SOURCES, "b.py": "def g():\n    return 2\n"}
        trees: Dict[str, ast.AST] = {path: ast.parse(text, filename=path) for path, text in changed.items()}
        with mock.patch.object(python_facts, "module", wraps=python_facts.module) as measured:
            design_measure.modules_of(trees, set(), "", changed, cache)
        self.assertEqual(["b.py"], [call.args[0] for call in measured.call_args_list])

    def test_nosync_rows_are_the_same_with_the_cache_and_without(self) -> None:
        cache = cache_over(Files.in_memory())
        plain = nosync_measure.rows(JVM, measure_cache.MeasureCache(Files.in_memory(), None, PACKAGE))
        cold = nosync_measure.rows(JVM, cache)
        with mock.patch.object(nosync_measure, "file_counts", side_effect=AssertionError("counted again")):
            warm = nosync_measure.rows(JVM, cache)
        self.assertEqual(([("sync-use", "A.scala", 1)], plain, plain), (plain, cold, warm))


if __name__ == "__main__":
    unittest.main()
