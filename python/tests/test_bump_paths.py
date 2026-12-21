"""bump_paths and the bump's fast path (bump_run.judge_diff): a pin-to-tag diff touching only paths no consumer gate runs skips that
consumer's `parity` rows (its pin step and `check` rows still run), any code path keeps the full parity, a path in no class refuses the
consumer (exit 2) and a diff that cannot be read keeps the full parity. Plus the library's own drift check of consumers/bump-classes.tsv:
every tracked path is classified and no row is dead. Over the same recording runner as test_bump (no real git)."""
import os
import pathlib
import re
import subprocess
import unittest
from typing import Any, Dict, List, Mapping, Sequence, Set

from ratchets import bump_cli, bump_paths, bump_table
from ratchets.tool_process import Captured, Command

from test_bump import TABLE, FakeRunner, at, host_of

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
CLASSES = """# a table
inert\tweb/*\tthe web page
inert\tpython/ratchets/bump_*.py\tthe bump tool
run\tpython/*\tthe engine
inert\tREADME.md\tdocs
"""
RULES = bump_paths.parse_rules(CLASSES)
TREE = ["python/ratchets/version.py", "python/ratchets/results.py", "web/app.js", "python/ratchets/bump_run.py", "python/ratchets/gate_run.py", "README.md"]


def asks_for_diff(command: Command, text: str) -> bool:
    return command.argv[0] == "bash" and "diff --name-only" in text


class DiffRunner(FakeRunner):
    """Answers the library diff with `changed` (and the tag's tree), or fails it with `rc`."""

    def __init__(self, changed: Sequence[str], rc: int = 0, tree: Sequence[str] = TREE, version_diff: Sequence[str] = (), **kwargs: Any):
        super().__init__(**kwargs)
        self.changed, self.rc, self.tree, self.version_diff = list(changed), rc, list(tree), list(version_diff)

    def answer(self, command: Command, text: str) -> Captured:
        return self.diff_reply() if asks_for_diff(command, text) else super().answer(command, text)

    def diff_reply(self) -> Captured:
        if self.rc != 0:
            return Captured(self.rc, "", "fatal: bad revision")
        lines = [*self.changed, bump_paths.TREE_MARK, *self.tree, bump_paths.VERSION_MARK, *self.version_diff]
        return Captured(0, "\n".join(lines) + "\n", "")


# what `git diff -U0 v0.34.0 v0.35.0 -- python/ratchets/version.py` printed (2026-12-22): its header lines included
VERSION_ONLY = ["diff --git a/python/ratchets/version.py b/python/ratchets/version.py", "index a5c7f58..b28d71c 100644",
                "--- a/python/ratchets/version.py", "+++ b/python/ratchets/version.py", "@@ -5 +5 @@ from __future__ import annotations",
                '-VERSION = "0.27.0"', '+VERSION = "0.28.0"']
HEADER = VERSION_ONLY[:5]


def kind_of(path: str, rules: Sequence[bump_paths.Rule]) -> str:
    rule = bump_paths.class_of(path, rules)
    return rule.kind if rule else "unclassified"


def bump(runner: FakeRunner, classes: Sequence[bump_paths.Rule] = RULES, only: Sequence[str] = ("service-a",)):
    said: List[str] = []
    code = bump_cli.bump_all(host_of(runner), bump_table.parse_table(TABLE, "/h"), "v0.10.0", only, False, now=lambda: 1000.0,
                             say=said.append, library_url="https://example.invalid/lib", runs_root="/runs", classes=classes)
    return code, "\n".join(said)


def runner_for(changed: Sequence[str], **kwargs: Any) -> DiffRunner:
    base = at("v0.8.1")
    return DiffRunner(changed, pins=base.pins, fail=base.fail, **kwargs)


class FastPathTest(unittest.TestCase):
    def test_a_diff_touching_only_inert_paths_skips_the_parity_but_not_the_pin_or_the_checks(self):
        runner = runner_for(["web/app.js", "python/ratchets/bump_run.py", "README.md"])
        code, said = bump(runner)
        self.assertEqual(code, 0, said)
        self.assertEqual(runner.ran_text("compare rows"), [], "parity rows skipped")
        self.assertTrue(runner.ran_text("checkout --quiet v0.10.0"), "the pin still moves")
        self.assertEqual(len(runner.ran_text("run gates")), 1, "the check rows still run")
        self.assertIn("parity skipped: v0.8.1..v0.10.0: all 3 changed paths are code no consumer gate runs", said)
        self.assertRegex(said, r"service-a\s+\S+ -> v0.10.0\s+skipped")
        self.assertIn("Parity skipped, all 3 changed paths", runner.messages[0])
        self.assertNotIn("every parity step passed", runner.messages[0])

    def test_a_release_changing_only_the_version_label_takes_the_fast_path(self):
        runner = runner_for(["python/ratchets/version.py", "README.md"], version_diff=VERSION_ONLY)
        code, said = bump(runner)
        self.assertEqual((code, runner.ran_text("compare rows")), (0, []), said)
        self.assertIn("all 2 changed paths are code no consumer gate runs; version label only", said)

    def test_a_version_diff_with_any_other_line_keeps_the_full_parity(self):
        runner = runner_for(["python/ratchets/version.py"], version_diff=[*VERSION_ONLY, '-"""old docstring"""', '+"""new docstring"""'])
        said = bump(runner)[1]
        self.assertEqual(len(runner.ran_text("compare rows")), 1, said)
        self.assertIn("python/ratchets/version.py", said)

    def test_a_results_change_keeps_the_full_parity_even_beside_the_version_label(self):
        runner = runner_for(["python/ratchets/version.py", "python/ratchets/results.py"], version_diff=VERSION_ONLY)
        said = bump(runner)[1]
        self.assertEqual(len(runner.ran_text("compare rows")), 1, said)
        self.assertIn("1 of 2 changed paths are code a gate runs: python/ratchets/results.py", said)

    def test_one_code_path_keeps_the_full_parity_and_names_it(self):
        runner = runner_for(["web/app.js", "python/ratchets/gate_run.py"])
        code, said = bump(runner)
        self.assertEqual(code, 0, said)
        self.assertEqual(len(runner.ran_text("compare rows")), 1)
        self.assertIn("full parity: v0.8.1..v0.10.0: 1 of 2 changed paths are code a gate runs: python/ratchets/gate_run.py", said)
        self.assertIn("every parity step passed", runner.messages[0])

    def test_a_path_in_no_class_refuses_the_consumer_as_could_not_tell(self):
        runner = runner_for(["web/app.js"], tree=[*TREE, "tools/new_thing.py"])
        code, said = bump(runner)
        self.assertEqual(code, 2, said)
        self.assertIn("1 path(s) in no class of consumers/bump-classes.tsv: tools/new_thing.py", said)
        self.assertEqual((runner.ran_text("compare rows"), runner.messages), ([], []))

    def test_a_diff_that_cannot_be_read_keeps_the_full_parity(self):
        runner = runner_for([], rc=128)
        code, said = bump(runner)
        self.assertEqual(code, 0, said)
        self.assertEqual(len(runner.ran_text("compare rows")), 1)
        self.assertIn("full parity: cannot read the library diff v0.8.1..v0.10.0", said)

    def test_an_empty_diff_is_not_judged_fast(self):
        runner = runner_for([])
        self.assertEqual(bump(runner)[0], 0)
        self.assertEqual(len(runner.ran_text("compare rows")), 1)

    def test_a_failing_check_still_stops_a_fast_bump(self):
        base = at("v0.8.1", fail={"run gates": (1, "a gate failed")})
        runner = DiffRunner(["README.md"], pins=base.pins, fail=base.fail)
        self.assertEqual(bump(runner)[0], 1)
        self.assertEqual(runner.messages, [])

    def test_no_class_table_means_the_full_parity(self):
        runner = runner_for(["README.md"])
        self.assertEqual(bump(runner, classes=())[0], 0)
        self.assertEqual(len(runner.ran_text("compare rows")), 1)
        self.assertEqual(runner.ran_text("diff --name-only"), [])


class RulesTest(unittest.TestCase):
    def test_the_first_matching_row_decides(self):
        self.assertEqual(kind_of("python/ratchets/bump_run.py", RULES), bump_paths.INERT)
        self.assertEqual(kind_of("python/ratchets/gate_run.py", RULES), bump_paths.RUN)

    def test_a_table_that_cannot_be_used_is_refused(self):
        for text in ("", "# only a comment\n", "maybe\tweb/*\tr\n", "run\tweb/*\n", "run\tweb/*\t \n"):
            with self.assertRaises(ValueError, msg=text):
                bump_paths.parse_rules(text)

    def test_the_diff_output_needs_its_marks(self):
        for text in ("web/app.js\n", f"web/app.js\n{bump_paths.TREE_MARK}\nREADME.md\n"):
            with self.assertRaises(ValueError):
                bump_paths.split_changes(text)


def imported_modules(text: str) -> Set[str]:
    """The `ratchets` modules a source imports (`from ratchets import a, b`, `from ratchets.a import x`)."""
    listed = re.findall(r"^\s*from ratchets(?:\.seams)? import ([\w, ]+)", text, re.M)
    return {name.strip() for line in listed for name in line.split(",") if name.strip()} | set(re.findall(r"^\s*from ratchets\.(\w+) import", text, re.M))


def inert_imports(texts: Mapping[str, str], inert: Set[str]) -> Dict[str, Set[str]]:
    return {path: imported_modules(text) & inert for path, text in texts.items()}


def sources(paths: Sequence[str]) -> Dict[str, str]:
    return {path: pathlib.Path(ROOT, path).read_text(encoding="utf-8") for path in paths}


def reachable(names: Set[str]) -> Set[str]:
    """`names` and every library module they import, transitively (a name with no module file of the engine is dropped)."""
    seen: Set[str] = set()
    todo = sorted(names)
    while todo:
        name = todo.pop()
        source = pathlib.Path(ROOT, "python", "ratchets", f"{name}.py")
        if name not in seen and source.is_file():
            seen.add(name)
            todo.extend(imported_modules(source.read_text(encoding="utf-8")))
    return seen


def tracked() -> List[str]:
    return subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split("\n")[:-1]


class VersionLabelTest(unittest.TestCase):
    """version_label_only: exactly one `VERSION = "..."` line out and one in, nothing else, is the label; each case kills one of its checks."""

    def test_the_label_alone_is_the_label(self):
        self.assertTrue(bump_paths.version_label_only(VERSION_ONLY))

    def test_a_second_version_line_added_is_not(self):
        self.assertFalse(bump_paths.version_label_only([*VERSION_ONLY, '+VERSION = "0.29.0"']))

    def test_two_version_lines_added_and_none_removed_is_not(self):
        self.assertFalse(bump_paths.version_label_only([*HEADER, '+VERSION = "0.28.0"', '+VERSION = "0.29.0"']))

    def test_two_version_lines_removed_and_none_added_is_not(self):
        self.assertFalse(bump_paths.version_label_only([*HEADER, '-VERSION = "0.27.0"', '-VERSION = "0.28.0"']))

    def test_the_label_replaced_by_another_line_is_not(self):
        self.assertFalse(bump_paths.version_label_only([*HEADER, '-VERSION = "0.27.0"', "+DEBUG = True"]))

    def test_code_after_the_label_on_its_line_is_not(self):
        self.assertFalse(bump_paths.version_label_only([*HEADER, '-VERSION = "0.27.0"', '+VERSION = "0.28.0"; import os']))

    def test_no_changed_line_is_not(self):
        self.assertFalse(bump_paths.version_label_only(HEADER))


class LibraryDriftTest(unittest.TestCase):
    """The library's own table, read from the checkout: every tracked path is in a class and no row is dead."""
    rules = bump_paths.parse_rules(pathlib.Path(ROOT, "consumers", "bump-classes.tsv").read_text(encoding="utf-8"))

    def test_every_tracked_path_is_classified(self):
        paths = tracked()
        self.assertGreater(len(paths), 300, "the listing is implausibly short")
        self.assertEqual(bump_paths.unclassified(paths, self.rules), [])

    def test_no_row_is_dead(self):
        self.assertEqual(bump_paths.dead_rules(tracked(), self.rules), [])

    def test_no_code_module_imports_an_inert_one(self):
        """An inert module a `run` module imports would be code a gate executes: the classification would lie."""
        modules = [path for path in tracked() if re.fullmatch(r"python/ratchets/[a-z_]+\.py", path)]
        inert = {os.path.basename(path)[:-3] for path in modules if kind_of(path, self.rules) == bump_paths.INERT}
        engine = sources([path for path in modules if kind_of(path, self.rules) == bump_paths.RUN])
        self.assertGreater(len(engine), 20, "the engine listing is implausibly short")
        self.assertEqual({path: names for path, names in inert_imports(engine, inert).items() if names}, {})

    def test_every_module_a_consumer_runs_or_that_one_imports_is_run(self):
        """README tells consumers to run `python3 -m ratchets.X`: X and everything it imports (transitively) is code a consumer executes."""
        named = set(re.findall(r"-m ratchets\.(\w+)", pathlib.Path(ROOT, "README.md").read_text(encoding="utf-8")))
        self.assertGreater(len(named), 8, "the README names implausibly few consumer-run modules")
        reached = reachable(named)
        self.assertTrue(named <= reached and "version" in reached, "the closure lost a named module or results.py's import of version")
        wrong = sorted(name for name in reached if kind_of(f"python/ratchets/{name}.py", self.rules) != bump_paths.RUN)
        self.assertEqual(wrong, [])

    def test_the_example_classes_parse_the_real_rows(self):
        self.assertEqual(kind_of("web/src/server.ts", self.rules), bump_paths.INERT)
        self.assertEqual(kind_of("python/ratchets/gate_base.py", self.rules), bump_paths.RUN)
        self.assertEqual(kind_of("bin/parity", self.rules), bump_paths.RUN)


if __name__ == "__main__":
    unittest.main()
