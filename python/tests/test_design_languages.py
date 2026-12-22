"""The design gate over several languages: the registry's `design-languages`, `design-source` and `design-modules` rows, the
introductions table and the split credit -- each through the real gate over a scratch repository, held red by a planted
violation and green again. Defaults are pinned too: a registry that names none of them reads Python alone."""
from __future__ import annotations

import contextlib
import io
import os
import unittest
from unittest import mock
from typing import Dict, List, Set, Tuple

from ratchets import config
from ratchets import design_check
from ratchets import design_languages
from ratchets import measure_cache
from ratchets import mobile_facts
from ratchets import naming_lint
from ratchets import tool_git
from ratchets.seams.tool_files import Files
from scratch_git import ScratchRepositoryCase, commit_all, scratch_git

REGISTRY = "\n".join([
    "setting\tpython-roots\tpkg",
    "setting\tdesign-rules\tdesign-rules.tsv",
    "setting\tdesign-exemptions\tdesign-exemptions.tsv",
    "setting\tdesign-baseline\tdesign-baseline.tsv",
    "setting\tdesign-languages\tpy scala swift kotlin js",
    "setting\tscala-modules\tapp",
    "design-source\tswift:prefix\tios/",
    "design-source\tkotlin:prefix\tandroid/",
    "design-source\tkotlin:contains\t/src/main/",
    "design-source\tjs:prefix\tweb/",
    "design-modules\tjs\tpython3 js_facts.py",
    "table\tdesign-exemptions.tsv\ttrailers=Naming:suffix,abbreviation|Design:effect,state,import-io,mixed,optional-boolean,thread-local|Coupling:fanout,distance,layer,unplaced,dircycle,databag,datafanout",
    "",
])
EXTRACTOR = '''import json
print(json.dumps([{"path": "web/a.js", "names": [], "effects": {}, "importIo": 0, "state": [], "statefulTypes": [],
                   "abstractTypes": 0, "optionalBooleans": 1, "imports": []}]))
'''
SCALA_BAD = "package app\n\ncase class Flag(on: Option[Boolean])\n"
SWIFT_BAD = "struct Flag {\n    let on: Bool?\n}\n"
KOTLIN_BAD = "class Flag(val on: Boolean?)\n"
OK_PY = "def fine(x):\n    return x\n"


def baseline_keys(text: str) -> List[Tuple[str, str]]:
    rows = [line.split("\t") for line in text.splitlines() if line.strip() and not line.startswith("#")]
    return [(r[0], r[1]) for r in rows if r[0] not in ("limit", "scanned")]


class DesignGateCase(ScratchRepositoryCase):
    registry = REGISTRY

    def setUp(self) -> None:
        super().setUp()
        self.old_cwd = os.getcwd()
        self.addCleanup(os.chdir, self.old_cwd)  # a gate run with --root enters the checkout
        self.commit({"ratchets.tsv": self.registry, "design-rules.tsv": "", "design-exemptions.tsv": "", "pkg/ok.py": OK_PY,
                     "js_facts.py": EXTRACTOR.replace('"optionalBooleans": 1', '"optionalBooleans": 0'),
                     "app/src/main/scala/Ok.scala": "package app\n\nobject Ok\n", "ios/Ok.swift": "struct Ok {}\n",
                     "android/app/src/main/Ok.kt": "class Ok\n"}, "start")

    def gate(self, command: str, *extra: str) -> Tuple[int, str]:
        said = io.StringIO()
        with contextlib.redirect_stderr(said), contextlib.redirect_stdout(said):
            code = design_check.main([command, "--root", self.repo, *extra])
        return code, said.getvalue()

    def baseline(self) -> str:
        with open(os.path.join(self.repo, "design-baseline.tsv"), encoding="utf-8") as handle:
            return handle.read()


class LanguageRowsTest(DesignGateCase):
    def test_each_language_is_read_and_held_red_by_a_planted_violation(self) -> None:
        planted = {"app/src/main/scala/Flag.scala": SCALA_BAD, "ios/Flag.swift": SWIFT_BAD, "android/app/src/main/Flag.kt": KOTLIN_BAD,
                   "js_facts.py": EXTRACTOR}
        self.commit(planted, "today's findings")
        self.assertEqual(0, self.gate("update")[0])
        self.assertEqual(sorted(("optional-boolean", p) for p in ("app/src/main/scala/Flag.scala", "ios/Flag.swift",
                                                                   "android/app/src/main/Flag.kt", "web/a.js")),
                         baseline_keys(self.baseline()))
        self.assertEqual(0, self.gate("check")[0])
        for path, text in {"app/src/main/scala/More.scala": SCALA_BAD, "ios/More.swift": SWIFT_BAD,
                           "android/app/src/main/More.kt": KOTLIN_BAD}.items():
            self.commit({path: text}, f"plant {path}")
            code, said = self.gate("check")
            self.assertEqual(1, code, f"{path}: {said}")
            self.assertIn(path, said)
            self.commit({path: None}, f"cut {path}")
            self.assertEqual(0, self.gate("check")[0])

    def test_the_scanned_rows_count_each_language_read(self) -> None:
        self.assertEqual(0, self.gate("update")[0])
        scanned = {line.split("\t")[1]: line.split("\t")[2] for line in self.baseline().splitlines() if line.startswith("scanned")}
        self.assertEqual({}, scanned)  # the baseline keeps no scanned row; the measure's own rows carry them
        names = design_check.scanned_of({"py": {"a": 1}, "scala": {"b": 1, "c": 2}, "js": {}})
        self.assertEqual({"python-files": 1, "scala-files": 2, "js-files": 0}, names)

    def test_a_file_outside_a_language_source_rows_is_not_held(self) -> None:
        self.assertEqual(0, self.gate("update")[0])
        self.commit({"android/app/src/test/Flag.kt": KOTLIN_BAD, "other/Flag.swift": SWIFT_BAD}, "not held")
        self.assertEqual(0, self.gate("check")[0])

    def test_languages_holds_only_those_rows(self) -> None:
        self.assertEqual(0, self.gate("update")[0])
        self.commit({"ios/Flag.swift": SWIFT_BAD}, "swift only")
        self.assertEqual(0, self.gate("check", "--languages", "py,kotlin")[0])
        self.assertEqual(1, self.gate("check", "--languages", "swift")[0])

    def test_update_of_some_languages_and_an_unenabled_one_could_not_measure(self) -> None:
        for argv in (("update", "--languages", "py"), ("check", "--languages", "cobol")):
            code, said = self.gate(*argv)
            self.assertEqual(2, code, said)

    def test_an_extractor_that_fails_or_prints_no_modules_could_not_measure(self) -> None:
        self.assertEqual(0, self.gate("update")[0])
        for script in ("import sys\nsys.exit(3)\n", "print('not json')\n", "print('{}')\n"):
            self.commit({"js_facts.py": script}, "broken extractor")
            code, said = self.gate("check")
            self.assertEqual(2, code, said)

    def test_a_python_class_in_a_swift_file_name_is_no_confusion(self) -> None:
        registry = config.parse(REGISTRY)
        self.assertEqual("swift", design_languages.language_of(registry, "ios/Flag.swift:Flag"))
        self.assertEqual("kotlin", design_languages.language_of(registry, "android/a/Flag.kt"))
        self.assertEqual("scala", design_languages.language_of(registry, "app/A.scala->app/B.scala"))
        self.assertEqual("js", design_languages.language_of(registry, "web/a.js:f"))
        self.assertEqual("py", design_languages.language_of(registry, "pkg/web/a.py"))


class MobileCacheTest(DesignGateCase):
    def modules(self, cache: measure_cache.MeasureCache, added: Set[str]):
        git, files = tool_git.Git.here(self.repo), Files.here()
        registry = config.load(files, self.repo, {})
        return design_languages.mobile_modules(git, files, registry, "swift", added, cache)

    def test_the_swift_modules_are_kept_for_the_set_of_texts_and_measured_again_when_one_changes(self) -> None:
        self.commit({"ios/Flag.swift": SWIFT_BAD}, "swift")
        cache = measure_cache.MeasureCache(Files.here(), os.path.join(self.repo, ".cache"), os.path.dirname(measure_cache.__file__))
        plain = self.modules(measure_cache.MeasureCache(Files.here(), None), set())
        cold = self.modules(cache, set())
        with mock.patch.object(mobile_facts, "modules", side_effect=AssertionError("measured again")):
            warm = self.modules(cache, set())
        self.assertEqual((plain, plain), (cold, warm))
        self.commit({"ios/Flag.swift": SWIFT_BAD + "// more\n"}, "changed")
        with mock.patch.object(mobile_facts, "modules", wraps=mobile_facts.modules) as measured:
            self.modules(cache, set())
            self.modules(cache, {"ios/Flag.swift"})
        self.assertEqual(2, measured.call_count)


class DefaultsTest(unittest.TestCase):
    def test_the_default_reads_python_alone_with_no_source_rows(self) -> None:
        registry = config.parse("")
        self.assertEqual(("py",), design_languages.enabled(registry))
        self.assertEqual("", registry.setting("design-introductions"))
        self.assertEqual("no", registry.setting("design-split-credit"))
        self.assertEqual("py", design_languages.language_of(registry, "any/path.py:f"))

    def test_the_languages_are_listed_in_the_librarys_order_and_each_must_be_known(self) -> None:
        self.assertEqual(("scala", "py", "kotlin"), design_languages.enabled(config.parse("setting\tdesign-languages\tkotlin py scala\n")))
        for value in ("cobol", "py cobol", ""):
            with self.assertRaises(ValueError, msg=value):
                design_languages.enabled(config.parse(f"setting\tdesign-languages\t{value}\n"))

    def test_malformed_source_and_module_rows_are_refused(self) -> None:
        for row in ("design-source\tswift\tios/", "design-source\tcobol:prefix\tx", "design-source\tswift:regex\tx", "design-modules\tcobol\tx",
                    "design-modules\tjs\ta\ndesign-modules\tjs\tb"):
            with self.assertRaises(ValueError, msg=row):
                config.parse(row + "\n")

    def test_every_match_kind_a_language_has_rows_of_must_hold(self) -> None:
        registry = config.parse(REGISTRY)
        held = lambda path: design_languages.source_held(registry, "kotlin", path)  # noqa: E731
        self.assertTrue(held("android/app/src/main/A.kt"))
        self.assertFalse(held("android/app/src/test/A.kt"))
        self.assertFalse(held("other/src/main/A.kt"))
        self.assertFalse(held("android/app/src/main/A.java"))


PY_REGISTRY = "\n".join(line for line in REGISTRY.splitlines() if not line.startswith(("setting\tdesign-languages", "design-")))
WHY = "first-read tree: the naming rules now read it, its findings frozen once so they only fall afterwards"


class IntroductionTest(DesignGateCase):
    registry = PY_REGISTRY + "\nsetting\tdesign-introductions\tdesign-introductions.tsv\ntable\tdesign-introductions.tsv\ttrailers=Design:scope\n"

    def legacy(self, count: int, start: int = 0) -> Dict[str, str]:
        return {f"pkg/legacy/m{i}.py": f"class Thing{i}Manager:\n    pass\n" for i in range(start, start + count)}

    def scope(self, limit: int) -> Dict[str, str]:
        return {"design-introductions.tsv": f"scope\tpkg/legacy/\t2026-12-20\t{WHY}\t{limit}\n"}

    def staged(self, files: Dict[str, str], message: str) -> int:
        """The files written, `update` run, all committed with `message`: one commit of a push; the update's exit."""
        for path, text in files.items():
            os.makedirs(os.path.dirname(os.path.join(self.repo, path)), exist_ok=True)
            with open(os.path.join(self.repo, path), "w", encoding="utf-8") as handle:
                handle.write(text)
        scratch_git(self.repo, "add", "-A")  # the gate reads the tracked files
        updated = self.gate("update")[0]
        commit_all(self.repo, message)
        return updated

    def push(self, files: Dict[str, str], message: str) -> Tuple[int, int, str]:
        """The files written, `update` run, all committed with `message`; the update's exit, the range's check exit and its words."""
        before = scratch_git(self.repo, "rev-parse", "HEAD")
        updated = self.staged(files, message)
        code, said = self.gate("check", "--range", f"{before}..HEAD")
        return updated, code, said

    def test_a_scope_the_push_introduces_freezes_what_it_finds_up_to_its_limit(self) -> None:
        self.assertEqual(0, self.gate("update")[0])
        updated, code, said = self.push({**self.legacy(2), **self.scope(2)}, "introduce legacy\n\nDesign: the naming rules now read pkg/legacy")
        self.assertEqual((0, 0), (updated, code), said)
        self.assertEqual(2, len(baseline_keys(self.baseline())))

    def test_the_same_findings_with_no_scope_are_growth(self) -> None:
        self.assertEqual(0, self.gate("update")[0])
        _, code, said = self.push(self.legacy(2), "plant\n\nDesign: legacy")
        self.assertEqual(1, code, said)

    def test_more_findings_than_the_scope_limit_are_growth(self) -> None:
        self.assertEqual(0, self.gate("update")[0])
        _, code, said = self.push({**self.legacy(3), **self.scope(2)}, "introduce\n\nDesign: the naming rules now read pkg/legacy")
        self.assertEqual(1, code, said)

    def test_a_scope_row_added_without_the_design_trailer_is_refused(self) -> None:
        self.assertEqual(0, self.gate("update")[0])
        _, code, said = self.push({**self.legacy(2), **self.scope(2)}, "introduce legacy with no trailer")
        self.assertEqual(1, code, said)
        self.assertIn("design-introductions.tsv", said)

    def test_a_scope_does_not_freeze_again_in_a_later_push(self) -> None:
        self.assertEqual(0, self.gate("update")[0])
        self.push({**self.legacy(2), **self.scope(2)}, "introduce legacy\n\nDesign: the naming rules now read pkg/legacy")
        _, code, said = self.push(self.legacy(1, start=2), "one more")
        self.assertEqual(1, code, said)

    def introduce(self, limit: int) -> None:
        """The commit adding the scope row with the two findings it freezes (`update` run first: the push starts recorded)."""
        self.assertEqual(0, self.gate("update")[0])
        self.staged({**self.legacy(2), **self.scope(limit)}, "introduce legacy\n\nDesign: the naming rules now read pkg/legacy")

    def checked_from(self, before: str) -> Tuple[int, str]:
        return self.gate("check", "--range", f"{before}..HEAD")

    def test_a_finding_new_in_a_later_commit_of_the_introducing_push_is_growth(self) -> None:
        before = scratch_git(self.repo, "rev-parse", "HEAD")
        self.introduce(limit=3)
        self.staged(self.legacy(1, start=2), "one more")
        code, said = self.checked_from(before)
        self.assertEqual(1, code, said)
        self.assertIn("pkg/legacy/m2.py", said)
        self.assertNotIn("pkg/legacy/m0.py", said)  # the introduction's own rows stay frozen

    def test_the_same_later_finding_in_a_push_after_the_introduction_is_growth(self) -> None:
        self.introduce(limit=3)
        before = scratch_git(self.repo, "rev-parse", "HEAD")
        self.staged(self.legacy(1, start=2), "one more")
        code, said = self.checked_from(before)
        self.assertEqual(1, code, said)
        self.assertIn("pkg/legacy/m2.py", said)

    def test_an_introduction_followed_by_a_clean_commit_holds(self) -> None:
        before = scratch_git(self.repo, "rev-parse", "HEAD")
        self.introduce(limit=2)
        self.staged({"pkg/legacy/fine.py": OK_PY}, "a clean module")
        code, said = self.checked_from(before)
        self.assertEqual(0, code, said)

    def kept(self, *indices: int) -> Dict[str, str]:
        """Design exemption rows keeping the legacy modules' suffix keys (the commit adding them needs `Naming:`)."""
        rows = [f"suffix\tpkg/legacy/m{i}.py:Thing{i}Manager\t2026-12-20\t{WHY}\t1\n" for i in indices]
        return {"design-exemptions.tsv": "".join(rows)}

    def kept_before_the_push(self) -> str:
        """Two legacy modules whose keys the exemption table keeps, committed before the push (with `Naming:`); the push's base."""
        self.assertEqual(0, self.staged({**self.legacy(2), **self.kept(0, 1)}, "keep two\n\nNaming: kept on purpose"))
        return scratch_git(self.repo, "rev-parse", "HEAD")

    def test_kept_keys_under_an_introduced_scope_do_not_count_against_its_limit(self) -> None:
        # four findings under the scope at the introducing commit, two of them kept: its baseline writes two, the limit is two
        before = self.kept_before_the_push()
        self.staged({**self.legacy(2, start=2), **self.scope(2)}, "introduce legacy\n\nDesign: the naming rules now read pkg/legacy")
        code, said = self.checked_from(before)
        self.assertEqual(0, code, said)
        self.assertEqual([("suffix", "pkg/legacy/m2.py:Thing2Manager"), ("suffix", "pkg/legacy/m3.py:Thing3Manager")],
                         sorted(baseline_keys(self.baseline())))

    def test_frozen_rows_past_the_limit_beside_kept_keys_are_growth(self) -> None:
        before = self.kept_before_the_push()
        self.staged({**self.legacy(3, start=2), **self.scope(2)}, "introduce legacy\n\nDesign: the naming rules now read pkg/legacy")
        code, said = self.checked_from(before)
        self.assertEqual(1, code, said)
        self.assertIn("pkg/legacy/m4.py", said)

    def test_a_key_kept_in_a_later_commit_of_the_introducing_push_is_judged_by_the_exemption_table(self) -> None:
        before = scratch_git(self.repo, "rev-parse", "HEAD")
        self.introduce(limit=2)
        self.staged({**self.legacy(1, start=2), **self.kept(2)}, "one more, kept with no trailer")
        code, said = self.checked_from(before)
        self.assertEqual(1, code, said)  # the exemption row lacks its `Naming:` trailer: the introduction does not admit it
        self.assertIn("pkg/legacy/m2.py", said)
        scratch_git(self.repo, "commit", "--amend", "-q", "-m", "one more, kept\n\nNaming: kept on purpose")
        code, said = self.checked_from(before)
        self.assertEqual(0, code, said)

    def test_a_row_that_is_no_scope_is_refused(self) -> None:
        self.assertEqual(0, self.gate("update")[0])
        row = {"design-introductions.tsv": f"suffix\tpkg/legacy/\t2026-12-20\t{WHY}\t2\n"}
        _, code, said = self.push(row, "wrong kind\n\nDesign: x")
        self.assertEqual(1, code, said)
        self.assertIn("not a scope row", said)

    def test_a_named_table_that_is_no_registry_table_could_not_measure(self) -> None:
        self.commit({"ratchets.tsv": self.registry.replace("table\tdesign-introductions.tsv\ttrailers=Design:scope\n", "")}, "drop")
        code, said = self.gate("check")
        self.assertEqual(2, code, said)


class ExtensionlessToolsTest(DesignGateCase):
    registry = PY_REGISTRY + "\nsetting\tpython-extensionless\tyes\n"
    TOOL = "#!/usr/bin/env python3\nCACHE = {}\n\n\ndef put(k, v):\n    CACHE[k] = v\n"

    def test_a_python_tool_with_no_extension_is_held_and_a_shell_one_is_not(self) -> None:
        self.assertEqual(0, self.gate("update")[0])
        self.commit({"pkg/run-shell": "#!/bin/sh\necho CACHE\n", "pkg/notes": "plain text\n"}, "not python")
        self.assertEqual(0, self.gate("check")[0])
        self.commit({"pkg/tool": self.TOOL}, "plant")
        code, said = self.gate("check")
        self.assertEqual(1, code, said)
        self.assertIn("pkg/tool", said)

    def test_by_default_it_is_not_read(self) -> None:
        self.commit({"ratchets.tsv": PY_REGISTRY + "\n", "pkg/tool": self.TOOL}, "plant, setting off")
        self.assertEqual(0, self.gate("update")[0])
        self.assertEqual([], baseline_keys(self.baseline()))


class NamingLintTest(DesignGateCase):
    registry = PY_REGISTRY + "\n"

    def lint(self, *extra: str) -> Tuple[int, str]:
        said = io.StringIO()
        with contextlib.redirect_stderr(said), contextlib.redirect_stdout(said):
            code = naming_lint.main(["check", "--root", self.repo, *extra])
        return code, said.getvalue()

    def test_two_names_with_the_same_words_in_another_order_block(self) -> None:
        self.assertEqual(0, self.lint()[0])
        self.commit({"pkg/prune_sweep.py": OK_PY, "pkg/sweep_prune.py": OK_PY}, "clash")
        code, said = self.lint()
        self.assertEqual(1, code, said)
        self.assertIn("prune_sweep", said)
        self.commit({"pkg/sweep_prune.py": None}, "renamed away")
        self.assertEqual(0, self.lint()[0])

    def test_an_unenabled_language_could_not_measure(self) -> None:
        self.assertEqual(2, self.lint("--languages", "swift")[0])


STORE = "from typing import Protocol\n\n\nclass {name}(Protocol):\n    def call(self) -> int: ...\n"
BASE_FILES = {
    "design-rules.tsv": "limit\tfanout\t1\tpy\n",
    "pkg/x.py": STORE.format(name="Port") + "\n\ndef f():\n    return 1\n\n\ndef g():\n    return 2\n",
    "pkg/z.py": STORE.format(name="Other") + "\n\ndef h():\n    return 3\n",
    "pkg/a.py": "from x import f, g\n\n\ndef use():\n    return f() + g()\n",
}
SPLIT_FILES = {
    "pkg/p.py": STORE.format(name="Part") + "\n\ndef f():\n    return 1\n",
    "pkg/x.py": STORE.format(name="Port") + "\n\ndef g():\n    return 2\n",
    "pkg/a.py": "from p import f\nfrom x import g\n\n\ndef use():\n    return f() + g()\n",
}
SPLIT_AND_MORE = {**SPLIT_FILES, "pkg/a.py": "from p import f\nfrom x import g\nfrom z import h\n\n\n"
                  "def use():\n    return f() + g() + h()\n"}


class SplitCreditTest(DesignGateCase):
    registry = PY_REGISTRY + "\nsetting\tdesign-split-credit\tyes\n"

    def setUp(self) -> None:
        super().setUp()
        self.commit(BASE_FILES, "base")
        self.assertEqual(0, self.gate("update")[0])
        self.commit({}, "baseline")

    def split(self, files: Dict[str, str], message: str = "split x\n\nCoupling: split of x into p") -> Tuple[int, str]:
        before = scratch_git(self.repo, "rev-parse", "HEAD")
        for path, text in files.items():
            with open(os.path.join(self.repo, path), "w", encoding="utf-8") as handle:
                handle.write(text)
        scratch_git(self.repo, "add", "-A")
        self.gate("update")
        commit_all(self.repo, message)
        return self.gate("check", "--range", f"{before}..HEAD")

    def test_a_split_that_moved_what_the_importer_read_is_credited(self) -> None:
        code, said = self.split(SPLIT_FILES)
        self.assertEqual(0, code, said)
        self.assertIn("fanout\tpkg/a.py\t2", self.baseline())

    def test_a_split_commit_that_also_gains_another_collaborator_is_refused(self) -> None:
        code, said = self.split(SPLIT_AND_MORE)
        self.assertEqual(1, code, said)
        self.assertIn("gained", said)

    def test_with_the_credit_on_only_a_split_trailer_raises_a_coupling_kind(self) -> None:
        code, said = self.split(SPLIT_FILES, "split x\n\nCoupling: carving x up")
        self.assertEqual(1, code, said)  # with the credit on, no other `Coupling:` trailer raises a Coupling kind

    def test_the_default_leaves_a_split_trailer_as_any_other_coupling_trailer(self) -> None:
        self.commit({"ratchets.tsv": PY_REGISTRY + "\n"}, "credit off")
        code, said = self.split(SPLIT_AND_MORE)
        self.assertEqual(0, code, said)

    def test_the_split_worktrees_are_removed(self) -> None:
        self.split(SPLIT_AND_MORE)
        self.assertEqual(1, len(scratch_git(self.repo, "worktree", "list").splitlines()))  # only the main worktree is left


if __name__ == "__main__":
    unittest.main()
