"""The consumer's registry (config.py: one row kind each, malformed rows refused) and the registered exception tables
(tables.py: a row's shape is could-not-read, its key form, its allowed keys, its limit, its trailer; the commit-msg hook's
staged check), and the why lint's union (reasons.py)."""
from __future__ import annotations

import contextlib
import io
import os
import tempfile
import unittest
from typing import Dict, List, Optional, Tuple

from ratchets import config, reasons, table_languages, tables, tool_git
from ratchets.seams.tool_files import Files, LocalDisk
from scratch_git import ROOT, ScratchRepositoryCase, scratch_git

WHY = "settlement poller: decides which sends to re-drive and reads the ledger in the same pass on purpose"
REGISTRY = ("setting\tgate-workflow\tci.yml\n"
            "trailer\tFixes-Red\ta red's fix\n"
            "plumbing\t.github/\tCI\n"
            "table\tex/exceptions.tsv\ttrailers=Design:mixed,copies,hand-json;key.mixed=method;key.copies=fileset;"
            "key.hand-json=source;only-keys.hand-json=a/Ld.scala\n"
            "table\tex/data.tsv\ttrailers=Length:table;limited=no;reason=data-table;key.table=member\n"
            "floor\tq/c.tsv:sources\t10\n"
            "fresh-input\tsuffix\t.scala\n"
            "drift-exempt\tlayers.tsv\thand-written layering\n")


def row(kind: str, key: str, limit: str = "3", why: str = WHY, added: str = "2026-12-19") -> str:
    return "\t".join([kind, key, added, why] + ([limit] if limit else [])) + "\n"


class TableLanguagesTest(unittest.TestCase):
    REGISTRY = ("table\tq/exceptions.tsv\ttrailers=Design:mixed\n"
                "floor\tq/design-baseline.tsv:python-files\t10\n"
                "quality-language\tnix\t\n"
                "quality-language\tswift\tbaseline=q/swift.tsv\n"
                "table-language\tq/exceptions.tsv\tPython,Scala\n"
                "table-language\tq/jvm-only.tsv\tJVM\n")

    def test_a_registered_table_with_no_language_is_named(self) -> None:
        registry = config.parse(self.REGISTRY)
        self.assertEqual(["q/exceptions.tsv", "q/design-baseline.tsv", "quality/nix-quality-baseline.tsv", "q/swift.tsv"], table_languages.registered(registry))
        self.assertEqual(["q/design-baseline.tsv", "quality/nix-quality-baseline.tsv", "q/swift.tsv"], table_languages.undeclared(registry))
        self.assertEqual((["Python", "Scala"], ["JVM"], []), (table_languages.of_table(registry, "q/exceptions.tsv"), table_languages.of_table(registry, "q/jvm-only.tsv"), table_languages.of_table(registry, "q/none.tsv")))

    def test_the_command_exits_1_naming_each_and_0_when_all_declare(self) -> None:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(1, tables.languages(config.parse(self.REGISTRY)))
            self.assertEqual(0, tables.languages(config.parse(self.REGISTRY + "table-language\tq/design-baseline.tsv\tPython\n"
                                                              "table-language\tquality/nix-quality-baseline.tsv\tNix\ntable-language\tq/swift.tsv\tSwift\n")))
        self.assertIn("q/swift.tsv: no `table-language` row", out.getvalue())
        self.assertIn("4 of 4 registered tables declare their language", out.getvalue())

    def test_a_malformed_language_is_refused(self) -> None:
        for bad in ("table-language\tq/a.tsv\t \n", "table-language\tq/a.tsv\tPython,\n", "table-language\tq/a.tsv\t9x\n"):
            with self.assertRaisesRegex(ValueError, "table-language"):
                config.parse(bad)
        with self.assertRaisesRegex(ValueError, "given twice"):
            config.parse("table-language\tq/a.tsv\tA\ntable-language\tq/a.tsv\tB\n")

    def test_this_repositorys_own_registry_declares_every_table_it_registers(self) -> None:
        registry = config.load(Files.here(), ROOT, {})
        self.assertGreater(len(table_languages.registered(registry)), 5, "the registry names its tables")
        self.assertEqual([], table_languages.undeclared(registry))


class ConfigTest(unittest.TestCase):
    def test_a_table_may_ask_for_distinct_whys(self) -> None:
        plain, strict = config.table_config("t.tsv", "trailers=Design:mixed"), config.table_config("t.tsv", "trailers=Design:mixed;distinct=yes")
        self.assertEqual((False, True), (plain.distinct, strict.distinct))

    def test_every_row_kind_is_read(self) -> None:
        c = config.parse(REGISTRY)
        self.assertEqual("ci.yml", c.setting("gate-workflow"))
        self.assertEqual("main", c.setting("main-branch"))  # a default
        self.assertIn("Fixes-Red", c.trailers)
        self.assertIn("Design", c.trailers)  # the defaults stay
        self.assertEqual((".github/",), c.plumbing)
        entry = c.table("ex/exceptions.tsv")
        assert entry is not None
        self.assertEqual(("mixed", "copies", "hand-json"), entry.kinds)
        self.assertEqual({"Design": ("mixed", "copies", "hand-json")}, dict(entry.trailers))
        self.assertEqual({"mixed": "method", "copies": "fileset", "hand-json": "source"}, dict(entry.key_forms))
        self.assertFalse(c.table("ex/data.tsv").limited)  # type: ignore[union-attr]
        self.assertEqual({"q/c.tsv:sources": 10.0}, dict(c.floors))
        self.assertEqual((".scala",), c.fresh_inputs["suffix"])
        self.assertEqual({"layers.tsv": "hand-written layering"}, dict(c.drift_exempt))

    def test_a_malformed_registry_is_an_error_naming_the_line(self) -> None:
        for text, said in (("setting\tno-such\tx\n", "unknown setting"), ("setting\tgate-workflow\ta\nsetting\tgate-workflow\tb\n", "twice"),
                           ("bogus\tx\ty\n", "unknown row kind"), ("table\tt.tsv\tlimited=maybe;kinds=a\n", "limited"),
                           ("table\tt.tsv\tkinds=a;key.a=shape\n", "key forms"), ("table\tt.tsv\tlimited=no\n", "needs `trailers=` or `kinds=`"),
                           ("floor\tsources\t10\n", "<baseline>:<name>"), ("fresh-input\tglob\t*\n", "suffix, prefix or path")):
            with self.subTest(text=text), self.assertRaisesRegex(ValueError, said):
                config.parse(text, "r.tsv")

    def test_no_file_is_the_defaults_and_the_environment_names_another(self) -> None:
        with tempfile.TemporaryDirectory() as root:
            files = Files(LocalDisk(), root)
            self.assertEqual(config.DEFAULT_TRAILERS, config.load(files, root, {}).trailers)
            with open(os.path.join(root, "other.tsv"), "w") as f:
                f.write("trailer\tPure-Move\ta move\n")
            self.assertIn("Pure-Move", config.load(files, root, {"RATCHETS_CONFIG": "other.tsv"}).trailers)


class ConfigInMemoryTest(unittest.TestCase):
    def test_the_registry_is_read_through_the_injected_files_and_the_environment_names_the_file(self) -> None:
        files = Files.in_memory("/work")
        self.assertEqual(config.Config(), config.load(files, "/work", {}))
        files.write_text("/work/ratchets.tsv", "trailer\tPure-Move\ta move\n")
        files.write_text("/work/other.tsv", "setting\tgate-workflow\tother.yml\n")
        self.assertIn("Pure-Move", config.load(files, "/work", {}).trailers)
        self.assertEqual("other.yml", config.load(files, "/work", {"RATCHETS_CONFIG": "other.tsv"}).setting("gate-workflow"))

    def test_a_malformed_registry_file_names_its_path_and_line(self) -> None:
        files = Files.in_memory("/work")
        files.write_text("/work/ratchets.tsv", "bogus\tx\ty\n")
        with self.assertRaisesRegex(ValueError, r"/work/ratchets.tsv:1: unknown row kind"):
            config.load(files, "/work", {})


class TablesTest(unittest.TestCase):
    REG = config.parse(REGISTRY)
    EX = REG.table("ex/exceptions.tsv")
    DATA = REG.table("ex/data.tsv")

    def refusals(self, entry: Optional[config.TableConfig], text: str, measured: Optional[Dict[Tuple[str, str], float]] = None) -> List[str]:
        assert entry is not None
        return tables.refusals(entry, text, measured, [])

    def test_a_held_row_at_its_limit_passes_and_off_it_is_refused(self) -> None:
        text = row("mixed", "a/A.scala:A.run")
        self.assertEqual([], self.refusals(self.EX, text, {("mixed", "a/A.scala:A.run"): 3.0}))
        self.assertTrue(any("past its exemption's limit" in p for p in self.refusals(self.EX, text, {("mixed", "a/A.scala:A.run"): 4.0})))
        self.assertTrue(any("strike its exemption" in p for p in self.refusals(self.EX, text, {})))

    def test_with_no_measure_the_rows_alone_are_checked(self) -> None:
        self.assertEqual([], self.refusals(self.EX, row("mixed", "a/A.scala:A.run")))

    def test_a_line_that_is_no_row_or_a_key_twice_cannot_be_read(self) -> None:
        for text in (row("mixed", "a/A.scala:A.run", limit=""), "mixed\n", row("mixed", "a/A.scala:A.run") * 2):
            with self.subTest(text=text), self.assertRaises(ValueError):
                self.refusals(self.EX, text)
        self.assertEqual([], self.refusals(self.DATA, row("table", "a/T.scala:Hosts.rows", limit="",
                                                          why="per-host policies: each host's pace and timeouts, read by the fetcher")))

    def test_a_key_off_its_form_or_outside_its_allowed_keys_is_refused(self) -> None:
        found = self.refusals(self.EX, row("mixed", "a/A.scala") + row("copies", "b.scala|a.scala")
                              + row("hand-json", "a/Other.scala") + row("hand-json", "a/Ld.scala"))
        self.assertIn("mixed a/A.scala: not a `method` key (the registry's key.mixed)", found)
        self.assertIn("copies b.scala|a.scala: not a `fileset` key (the registry's key.copies)", found)
        self.assertIn("hand-json a/Other.scala: a hand-json row is held only for a/Ld.scala; fix this key instead", found)
        self.assertFalse(any("a/Ld.scala:" in p or p.startswith("hand-json a/Ld.scala") for p in found))

    def test_a_row_of_another_kind_a_generic_why_and_a_bad_date_are_refused(self) -> None:
        found = self.refusals(self.EX, row("sleep-use", "a/S.scala") + row("mixed", "a/A.scala:A.run", why="runner: it is needed for now", added="soon"))
        self.assertTrue(any("not a mixed / copies / hand-json row" in p for p in found), found)
        self.assertTrue(any("`needed` is generic" in p for p in found), found)
        self.assertTrue(any("no YYYY-MM-DD date" in p for p in found), found)

    def test_the_cli_exits_2_with_no_table_or_a_missing_measure_and_1_on_a_refusal(self) -> None:
        old = os.getcwd()
        with tempfile.TemporaryDirectory() as root:
            os.chdir(root)
            try:
                quiet = io.StringIO()
                with contextlib.redirect_stdout(quiet), contextlib.redirect_stderr(quiet):
                    self.assertEqual(2, tables.main(["check"]))  # no registry: no table
                    with open("ratchets.tsv", "w") as f:
                        f.write(REGISTRY)
                    os.makedirs("ex")
                    with open("ex/exceptions.tsv", "w") as f:
                        f.write(row("mixed", "a/A.scala:A.run"))
                    self.assertEqual(2, tables.main(["check", "--current", "missing.tsv"]))
                    with open("rows.tsv", "w") as f:
                        f.write("mixed\ta/A.scala:A.run\t3\n")
                    self.assertEqual(0, tables.main(["check", "--table", "ex/exceptions.tsv", "--current", "rows.tsv"]))
                    with open("rows.tsv", "w") as f:
                        f.write("mixed\ta/A.scala:A.run\t5\n")
                    self.assertEqual(1, tables.main(["check", "--table", "ex/exceptions.tsv", "--current", "rows.tsv"]))
                    self.assertEqual(2, tables.main(["check", "--table", "ex/unregistered.tsv"]))
                self.assertIn("past its exemption's limit 3", quiet.getvalue())
            finally:
                os.chdir(old)


class StagedTest(ScratchRepositoryCase):
    def test_a_staged_row_added_needs_its_trailer_in_the_message_being_written(self) -> None:
        self.commit({"README": "base\n"}, "base")
        os.makedirs(os.path.join(self.repo, "ex"))
        with open(os.path.join(self.repo, "ex/exceptions.tsv"), "w") as f:
            f.write(row("mixed", "a/A.scala:A.run"))
        scratch_git(self.repo, "add", "ex/exceptions.tsv")
        repo = tool_git.SubprocessGitRepo.here(self.repo)
        registry = config.parse(REGISTRY)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            refused = tables.staged(registry, ["ex/exceptions.tsv"], "keep it\n\nwhy\n\nCo-Authored-By: x <x@x>\n", repo)
            passed = tables.staged(registry, ["ex/exceptions.tsv"], f"keep it\n\nwhy\n\nDesign: {WHY}\n", repo)
        self.assertEqual((1, 0), (refused, passed))
        self.assertIn("staged commit: exemption mixed a/A.scala:A.run added (no `Design: <why>` trailer", out.getvalue())


class ReasonUnionTest(unittest.TestCase):
    def test_every_name_the_key_spells_is_left_out_of_the_size(self) -> None:
        self.assertEqual({"a/b/C.scala:C.run", "C.run", "run"}, reasons.key_names("a/b/C.scala:C.run"))
        self.assertIn("pkg.Holder", reasons.key_names("pkg.Holder"))
        self.assertIn("Holder", reasons.key_names("pkg.Holder"))
        padded = "runner: C.run run C.run run C.run run C.run run"
        self.assertTrue(any("the class's name is the whole reason" in p or "too short" in p
                            for p in reasons.reason_problems("a/b/C.scala:C.run", padded)))

    def test_a_specific_role_led_why_passes_and_each_generic_phrase_is_named(self) -> None:
        self.assertEqual([], reasons.reason_problems("a/b/C.scala:C.run", WHY))
        found = reasons.reason_problems("x", "runner: a legacy god class, too big, refactor later, it is required")
        for phrase in ("legacy", "big class", "too many", "later", "needed"):
            self.assertTrue(any(f"`{phrase}` is generic" in p for p in found), (phrase, found))


if __name__ == "__main__":
    unittest.main()
