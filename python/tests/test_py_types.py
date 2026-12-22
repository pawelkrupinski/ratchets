"""The strict typing gate (py_types.py over pyright_run.py): the two kinds and their keys, pyright's staging and its run (over a
recording runner), the gate's verdicts over a scratch repository and a fake pyright (a rise refused whatever a commit says unless
the registry's `pyright-trailer` admits it, `pyright-other` never admitted, the fall lock, a file with debt and no row, the
measures that are no verdict: fewer files analyzed than asked, a vacuity floor), and ONE run of the real pinned pyright over a
planted file (skipped where node and npm are not installed). Moved from core's test_python_types.py and agentctl's types gate."""
from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import unittest
from typing import Dict, List, Optional, Sequence, Tuple, Union

from ratchets import py_types, pyright_run, tool_process
from ratchets.seams.tool_files import Files
from scratch_git import ScratchRepositoryCase, entered_checkout

CLEAN = "def add(a: int, b: int) -> int:\n    return a + b\n"
UNTYPED = "def add(a, b) -> int:\n    return a + b\n"
UNUSED_IMPORT = "import os\n\n\ndef one() -> int:\n    return 1\n"
BASELINE = "quality/types-baseline.tsv"
DEBT_RULE, OTHER_RULE = "reportMissingParameterType", "reportUnusedImport"
Found = Tuple[str, str, Optional[str]]  # file, severity, rule


def diagnostics_of(*found: Found, analyzed: Optional[int] = None) -> pyright_run.Diagnostics:
    return pyright_run.Diagnostics([pyright_run.Diagnostic(*f) for f in found], len(found) if analyzed is None else analyzed)


class Kinds(unittest.TestCase):
    def test_a_missing_or_unknown_type_is_annotation_debt_and_every_other_rule_is_not(self) -> None:
        for rule in ("reportUnknownParameterType", "reportMissingParameterType", "reportMissingTypeArgument"):
            self.assertEqual("pyright", py_types.kind_of(rule, "pyright"), rule)
        for rule in ("reportOptionalMemberAccess", "reportArgumentType", "reportUnusedImport", None):
            self.assertEqual("pyright-other", py_types.kind_of(rule, "pyright"), rule)

    def test_the_debt_kind_is_the_registrys_name(self) -> None:
        self.assertEqual("pyright-errors", py_types.kind_of("reportUnknownParameterType", "pyright-errors"))

    def test_rows_count_only_errors_of_the_files_asked_and_write_no_row_for_a_clean_file(self) -> None:
        found = diagnostics_of(("a.py", "error", DEBT_RULE), ("a.py", "error", DEBT_RULE), ("a.py", "error", OTHER_RULE),
                               ("a.py", "warning", "reportUnknownVariableType"), ("other.py", "error", OTHER_RULE))
        self.assertEqual([("limit", "pyright", 0.0), ("limit", "pyright-other", 0.0), ("pyright", "a.py", 2.0), ("pyright-other", "a.py", 1.0)],
                         py_types.rows_of(["a.py", "b.py"], found, "file", "pyright"))

    def test_a_file_holding_a_skip_marker_is_neither_checked_nor_held(self) -> None:
        tracked = ["scripts/a.py", "scripts/a_test.py", "scripts/b"]
        everywhere, no_script = (lambda path: True), (lambda path: False)
        self.assertEqual(["scripts/a.py", "scripts/a_test.py"], py_types.python_among(tracked, False, everywhere, no_script))
        self.assertEqual(["scripts/a.py"], py_types.python_among(tracked, False, everywhere, no_script, ["_test.py"]))
        self.assertEqual(["scripts/a.py", "scripts/b"], py_types.python_among(tracked, True, everywhere, everywhere, ["_test.py"]))

    def test_a_module_key_is_the_name_without_py(self) -> None:
        found = diagnostics_of(("lib/x/alerts.py", "error", DEBT_RULE))
        self.assertEqual(("pyright", "alerts", 1.0), py_types.rows_of(["lib/x/alerts.py"], found, "module", "pyright")[2])


    def test_the_errors_listing_names_each_error_with_its_line_and_rule_and_skips_warnings(self) -> None:
        found = pyright_run.Diagnostics([pyright_run.Diagnostic("a.py", "error", DEBT_RULE, 3, "Type of parameter \"a\" is unknown"),
                                         pyright_run.Diagnostic("a.py", "warning", "reportUnknownVariableType", 4, "x"),
                                         pyright_run.Diagnostic("b.py", "error", None, 1, "invalid syntax")], 2)
        self.assertEqual(['a.py:3: Type of parameter "a" is unknown  [reportMissingParameterType]', "b.py:1: invalid syntax"], py_types.error_lines(found))


class Staging(unittest.TestCase):
    def test_a_hidden_directory_and_an_extension_less_tool_are_staged_not_read_in_place(self) -> None:
        self.assertTrue(pyright_run.needs_staging(".claude/hooks/x.py"))
        self.assertTrue(pyright_run.needs_staging("bin/gov-sbt"))
        self.assertFalse(pyright_run.needs_staging("bin/x.py"))

    def test_the_staged_config_puts_extra_paths_absolute_with_each_originals_directory_and_the_checkout(self) -> None:
        staged = {"/s/staged__bin__tool.extensionless.py": "bin/tool"}
        config_of = pyright_run.staged_config("/co", {"pythonVersion": "3.12", "extraPaths": ["lib"]}, staged)
        self.assertEqual(["/co/lib", "/co/bin", "/co"], config_of["extraPaths"])
        self.assertEqual("3.12", config_of["pythonVersion"])

    def test_a_staged_copy_reports_under_its_originals_name(self) -> None:
        raw = {"file": "/s/staged__bin__tool.extensionless.py", "severity": "error", "rule": None}
        self.assertEqual(pyright_run.Diagnostic("bin/tool", "error", None, 3, "bad"),
                         pyright_run.diagnostic_of({**raw, "range": {"start": {"line": 2}}, "message": "bad\nmore"}, "/co",
                                                   {"/s/staged__bin__tool.extensionless.py": "bin/tool"}))


class FakeNode(tool_process.RecordingRunner):
    """node, npm and pyright as one recording runner: every `node <entry> ...` answers `report` (the file of each run's
    config read from the command), `--version` probes answer `present`."""

    def __init__(self, files: Files, reports: Sequence[Union[str, Tuple[int, str]]], present: bool = True) -> None:
        super().__init__()
        self.files, self.reports, self.present = files, list(reports), present
        self.configs: List[Dict[str, object]] = []

    def captured(self, command: tool_process.Command) -> tool_process.Captured:
        argv = list(command.argv)
        if argv[1:] == ["--version"]:
            return tool_process.Captured(0 if self.present else 127, "", "")
        if argv[0] == "npm":  # `npm ci` builds the entry script where the toolchain installs it
            build = command.cwd or ""
            self.files.write_text(os.path.join(build, "node_modules", "pyright", "index.js"), "// pyright\n")
            return tool_process.Captured(0, "", "")
        self.configs.append(json.loads(self.files.read_text(argv[argv.index("--project") + 1])))
        answer = self.reports.pop(0)
        code, out = answer if isinstance(answer, tuple) else (0, answer)
        return tool_process.Captured(code, out, "")


def report(*diagnostics: Tuple[str, str, Optional[str]], analyzed: int) -> str:
    return json.dumps({"generalDiagnostics": [{"file": f, "severity": s, **({"rule": r} if r else {})} for f, s, r in diagnostics],
                       "summary": {"filesAnalyzed": analyzed}})


class PyrightRun(unittest.TestCase):
    def setUp(self) -> None:
        self.files = Files.in_memory("/work")
        self.checkout = "/work/co"
        self.files.write_text("/work/co/pyrightconfig.json", json.dumps({"extraPaths": ["lib"]}))
        self.files.write_text("/work/co/bin/tool", "#!/usr/bin/env python3\n")
        self.files.write_text("/work/co/a.py", "")
        self.sources = "/work/sources"
        for name in ("package.json", "package-lock.json"):
            self.files.write_text(os.path.join(self.sources, name), "{}")

    def pyright(self, runner: FakeNode, env: Optional[Dict[str, str]] = None) -> pyright_run.Pyright:
        self.enterContext(contextlib.redirect_stderr(io.StringIO()))  # the toolchain says it is installing
        return pyright_run.Pyright(self.files, runner, {"RATCHETS_TOOL_CACHE": "/work/cache", "PYTHONPATH": "/lib", **(env or {})}, self.sources)

    def test_one_run_for_the_files_in_place_and_one_for_the_staged_copies_each_under_its_own_config(self) -> None:
        runner = FakeNode(self.files, [report((f"{self.checkout}/a.py", "error", DEBT_RULE), analyzed=1),
                                       report(("/s/x", "error", None), analyzed=1)])
        found = self.pyright(runner).diagnostics(self.checkout, ["a.py", "bin/tool"], "pyrightconfig.json")
        self.assertEqual(2, found.analyzed)
        self.assertEqual("a.py", found.found[0].file)
        self.assertEqual(2, len(runner.configs))
        self.assertEqual(["lib"], runner.configs[0]["extraPaths"])  # the checkout's own config, as it is
        self.assertEqual(["/work/co/lib", "/work/co/bin", "/work/co"], runner.configs[1]["extraPaths"])  # the staged run's

    def test_pyright_runs_without_pythonpath_so_the_verdict_never_depends_on_the_caller(self) -> None:
        runner = FakeNode(self.files, [report(analyzed=1)])
        self.pyright(runner).diagnostics(self.checkout, ["a.py"], "pyrightconfig.json")
        ran = [c for c in runner.commands if c.argv[0] == "node" and "--outputjson" in c.argv]
        self.assertEqual(1, len(ran))
        self.assertNotIn("PYTHONPATH", ran[0].env)
        self.assertEqual(self.checkout, ran[0].cwd)

    def test_a_python_directory_goes_first_on_the_path_of_each_run_and_the_pyright_it_came_from_is_unchanged(self) -> None:
        runner = FakeNode(self.files, [report(analyzed=1)])
        plain = self.pyright(runner, {"PATH": "/usr/bin"})
        plain.using("/venv/bin").diagnostics(self.checkout, ["a.py"], "pyrightconfig.json")
        ran = [c for c in runner.commands if c.argv[0] == "node" and "--outputjson" in c.argv]
        self.assertEqual("/venv/bin" + os.pathsep + "/usr/bin", ran[0].env["PATH"])
        self.assertEqual("", plain.python_directory)

    def test_nothing_asked_is_no_verdict(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "no file to check"):
            self.pyright(FakeNode(self.files, [])).diagnostics(self.checkout, [], "pyrightconfig.json")

    def test_a_failed_run_and_an_unreadable_report_are_errors_not_empty_results(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "exited 2"):
            self.pyright(FakeNode(self.files, [(2, "")])).diagnostics(self.checkout, ["a.py"], "pyrightconfig.json")
        with self.assertRaisesRegex(RuntimeError, "no JSON report"):
            self.pyright(FakeNode(self.files, ["not json"])).diagnostics(self.checkout, ["a.py"], "pyrightconfig.json")

    def test_a_machine_without_node_says_so_before_installing(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "node is not installed; npm is not installed"):
            self.pyright(FakeNode(self.files, [], present=False)).diagnostics(self.checkout, ["a.py"], "pyrightconfig.json")


class ShellAnswers(tool_process.RecordingRunner):
    """The registry's commands as a runner: `false` fails, anything else prints its `echo` words, one a line."""

    def captured(self, command: tool_process.Command) -> tool_process.Captured:
        text = command.argv[2]
        if text in ("true", "false"):
            return tool_process.Captured(0 if text == "true" else 1, "", "")
        return tool_process.Captured(0, "".join(part.replace("echo ", "") + "\n" for part in text.split("; ")), "")


class FakePyright(pyright_run.Pyright):
    """pyright_run.Pyright answering a fixed report: the files it was asked and the python directory it was given are kept."""

    def __init__(self, found: pyright_run.Diagnostics) -> None:
        self.found = found
        self.asked: List[str] = []
        self.directory: Optional[str] = None

    def using(self, python_directory: str) -> "FakePyright":
        self.directory = python_directory
        return self

    def diagnostics(self, checkout: str, files: Sequence[str], config: str) -> pyright_run.Diagnostics:
        self.asked = list(files)
        return self.found


REGISTRY = "".join(line + "\n" for line in (f"setting\tpyright-baseline\t{BASELINE}", "setting\tpyright-roots\tsrc",
                                              f"floor\t{BASELINE}:python-files\t2"))
ROWS = "limit\tpyright\t0\nlimit\tpyright-other\t0\npyright\tsrc/a.py\t2\n"


class TypesGate(ScratchRepositoryCase):
    registry_extra = ""

    def setUp(self) -> None:
        super().setUp()
        self.old_cwd = os.getcwd()
        self.addCleanup(os.chdir, self.old_cwd)
        self.commit({"ratchets.tsv": REGISTRY + self.registry_extra, "src/a.py": UNTYPED, "src/b.py": CLEAN, BASELINE: ROWS}, "base")
        self.base = self.commit({"README": "x"}, "base")

    def run_gate(self, command: str, found: pyright_run.Diagnostics, rng: Optional[str] = None,
                 paths: Optional[Sequence[str]] = None) -> Tuple[int, str]:
        _, git, checkout = entered_checkout(self.repo)
        said = io.StringIO()
        self.pyright = FakePyright(found)
        with contextlib.redirect_stderr(said), contextlib.redirect_stdout(said):
            code = py_types.ratchet_of_gate(git, checkout, command, [rng] if rng else [], lambda: self.pyright, paths, ShellAnswers)
        return code, said.getvalue()

    def check(self, found: pyright_run.Diagnostics, rng: Optional[str] = None) -> Tuple[int, str]:
        return self.run_gate("check", found, rng)

    def baseline(self) -> str:
        with open(os.path.join(self.repo, BASELINE), encoding="utf-8") as handle:
            return handle.read()


def at(file: str, count: int, rule: str = DEBT_RULE) -> List[Found]:
    return [(file, "error", rule)] * count


class Verdicts(TypesGate):
    def test_the_baseline_itself_passes_and_names_what_it_read(self) -> None:
        code, out = self.check(diagnostics_of(*at("src/a.py", 2), analyzed=2))
        self.assertEqual(0, code, out)
        self.assertIn("within", out)

    def test_the_gate_asks_pyright_for_the_tracked_python_under_its_roots_only(self) -> None:
        self.commit({"elsewhere/c.py": UNTYPED, "src/notes.txt": "x"}, "more")
        _, git, checkout = entered_checkout(self.repo)
        self.assertEqual(["src/a.py", "src/b.py"], py_types.tracked_python(git, checkout))

    def test_a_row_rising_is_refused(self) -> None:
        code, out = self.check(diagnostics_of(*at("src/a.py", 3), analyzed=2))
        self.assertEqual(1, code, out)
        self.assertIn("pyright src/a.py: 3, past its baseline 2", out)

    def test_a_clean_file_gaining_debt_is_refused_as_a_row_past_its_limit(self) -> None:
        code, out = self.check(diagnostics_of(*at("src/a.py", 2), *at("src/b.py", 1), analyzed=2))
        self.assertEqual(1, code, out)
        self.assertIn("pyright src/b.py: 1, past the limit 0 (no baseline row)", out)

    def test_every_other_rule_is_refused_with_no_row_to_hide_in(self) -> None:
        code, out = self.check(diagnostics_of(*at("src/a.py", 2), *at("src/b.py", 1, OTHER_RULE), analyzed=2))
        self.assertEqual(1, code, out)
        self.assertIn("pyright-other src/b.py: 1", out)

    def test_a_fall_is_refused_until_update_records_it_and_update_writes_the_fall_only(self) -> None:
        fallen = diagnostics_of(*at("src/a.py", 1), analyzed=2)
        code, out = self.check(fallen)
        self.assertEqual(1, code, out)
        self.assertIn("UNRECORDED", out)
        code, out = self.run_gate("update", fallen)
        self.assertEqual(0, code, out)
        self.assertIn("pyright\tsrc/a.py\t1\n", self.baseline())
        self.assertEqual(0, self.check(fallen)[0])

    def test_update_records_no_rise_and_no_other_row(self) -> None:
        code, out = self.run_gate("update", diagnostics_of(*at("src/a.py", 2), *at("src/b.py", 1, OTHER_RULE), analyzed=2))
        self.assertNotEqual(0, code, out)
        self.assertNotIn("pyright-other\tsrc/b.py", self.baseline())

    def test_a_baseline_grown_in_a_range_is_refused_whatever_trailer_the_commit_carries(self) -> None:
        before = self.commit({"README": "y"}, "before")
        grown = ROWS.replace("src/a.py\t2", "src/a.py\t3")
        head = self.commit({BASELINE: grown}, "more debt\n\nTyping: the parser's untyped entry")
        code, out = self.check(diagnostics_of(*at("src/a.py", 3), analyzed=2), f"{before}..{head}")
        self.assertEqual(1, code, out)
        self.assertIn("GREW", out)

    def test_fewer_files_analyzed_than_asked_is_no_verdict(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "analyzed 1 of 2 files"):
            self.check(diagnostics_of(*at("src/a.py", 2), analyzed=1))

    def test_a_measure_that_read_fewer_files_than_the_floor_is_could_not_measure(self) -> None:
        self.commit({"src/b.py": None}, "drop b")
        code, out = self.check(diagnostics_of(*at("src/a.py", 2), analyzed=1))
        self.assertEqual(2, code, out)
        self.assertIn("expected at least 2", out)

    def test_no_pyright_roots_is_an_error_not_an_empty_scan(self) -> None:
        self.commit({"ratchets.tsv": REGISTRY.replace("pyright-roots\tsrc", "pyright-roots\t ")}, "no roots")
        with self.assertRaisesRegex(ValueError, "no `setting pyright-roots`"):
            self.check(diagnostics_of(analyzed=0))


class Trailer(TypesGate):
    registry_extra = "setting\tpyright-trailer\tTyping\nsetting\tpyright-debt-kind\tpyright-errors\n"

    def setUp(self) -> None:
        super().setUp()
        self.commit({BASELINE: ROWS.replace("pyright\t", "pyright-errors\t").replace("limit\tpyright-errors", "limit\tpyright-errors")}, "kind")
        self.base = self.commit({"README": "z"}, "base 2")

    def test_the_trailer_admits_a_rise_of_the_debt_kind_and_the_commit_without_it_does_not(self) -> None:
        grown = ROWS.replace("pyright\t", "pyright-errors\t").replace("src/a.py\t2", "src/a.py\t3")
        head = self.commit({BASELINE: grown}, "more debt\n\nTyping: the parser's untyped entry")
        found = diagnostics_of(*at("src/a.py", 3), analyzed=2)
        self.assertEqual(0, self.check(found, f"{self.base}..{head}")[0])
        bare = self.commit({BASELINE: grown.replace("src/a.py\t3", "src/a.py\t4")}, "more debt, no trailer")
        code, out = self.check(diagnostics_of(*at("src/a.py", 4), analyzed=2), f"{self.base}..{bare}")
        self.assertEqual(1, code, out)

    def test_update_writes_the_limits_in_the_headers_order_and_two_runs_write_the_same_bytes(self) -> None:
        found = diagnostics_of(*at("src/a.py", 2), analyzed=2)
        self.assertEqual(0, self.run_gate("update", found)[0])
        first = self.baseline()
        self.assertEqual(0, self.run_gate("update", found)[0])
        self.assertEqual(first, self.baseline())
        limits = [line for line in first.splitlines() if line.startswith("limit\t")]
        self.assertEqual(["limit\tpyright-errors\t0", "limit\tpyright-other\t0"], limits)

    def test_the_trailer_never_admits_the_other_kind(self) -> None:
        grown = ROWS.replace("pyright\t", "pyright-errors\t") + "pyright-other\tsrc/b.py\t1\n"
        head = self.commit({BASELINE: grown}, "other\n\nTyping: a possibly-None access")
        code, out = self.check(diagnostics_of(*at("src/a.py", 2), *at("src/b.py", 1, OTHER_RULE), analyzed=2), f"{self.base}..{head}")
        self.assertEqual(1, code, out)




@unittest.skipUnless(shutil.which("node") and shutil.which("npm"), "node and npm are needed once to install the pinned pyright")
class RealPyright(ScratchRepositoryCase):
    """The pinned pyright itself, over a planted repository: the harness parses the real report, not a copy of one."""

    def verdict(self, text: str, *extra: str) -> Tuple[int, str]:
        config_text = json.dumps({"typeCheckingMode": "strict", "pythonVersion": "3.9", "reportMissingModuleSource": "none"})
        self.commit({"ratchets.tsv": REGISTRY.replace(":python-files\t2", ":python-files\t1") + "".join(extra), "pyrightconfig.json": config_text,
                     "src/a.py": text, BASELINE: "limit\tpyright\t0\nlimit\tpyright-other\t0\n"}, "start")
        done = self.run_python("-m", "ratchets.py_types", "check", "--root", self.repo)
        return done.returncode, done.stderr + done.stdout

    def test_clean_code_holds_and_each_kind_of_planted_error_turns_it_red(self) -> None:
        self.assertEqual(0, self.verdict(CLEAN)[0])
        code, out = self.verdict(UNTYPED)
        self.assertEqual(1, code, out)
        self.assertRegex(out, r"- pyright src/a.py: \d+, past the limit 0")
        code, out = self.verdict(UNUSED_IMPORT)
        self.assertEqual(1, code, out)
        self.assertIn("pyright-other src/a.py: 1", out)


if __name__ == "__main__":
    unittest.main()


class PushPaths(TypesGate):
    """`check --paths`: a push's own files are type-checked and every other file keeps its baseline row."""

    def test_only_the_listed_files_are_asked_and_the_others_keep_their_rows(self) -> None:
        code, out = self.run_gate("check", diagnostics_of(*at("src/b.py", 0), analyzed=1), paths=["src/b.py"])
        self.assertEqual(0, code, out)
        self.assertEqual(["src/b.py"], self.pyright.asked)

    def test_a_listed_file_gaining_debt_is_refused_while_an_unlisted_one_is_not_looked_at(self) -> None:
        code, out = self.run_gate("check", diagnostics_of(*at("src/b.py", 1), analyzed=1), paths=["src/b.py"])
        self.assertEqual(1, code, out)
        self.assertIn("pyright src/b.py: 1, past the limit 0", out)

    def test_a_listed_file_losing_debt_is_an_unrecorded_fall_and_an_unlisted_row_is_not_one(self) -> None:
        code, out = self.run_gate("check", diagnostics_of(*at("src/a.py", 1), analyzed=1), paths=["src/a.py"])
        self.assertEqual(1, code, out)
        self.assertIn("UNRECORDED", out)

    def test_a_push_with_no_python_asks_pyright_nothing_and_holds(self) -> None:
        code, out = self.run_gate("check", diagnostics_of(analyzed=0), paths=["README"])
        self.assertEqual(0, code, out)
        self.assertEqual([], self.pyright.asked)

    def test_the_vacuity_floor_counts_every_tracked_file_not_the_listed_ones(self) -> None:
        self.commit({"src/b.py": None}, "drop b")
        code, out = self.run_gate("check", diagnostics_of(*at("src/a.py", 2), analyzed=1), paths=["src/a.py"])
        self.assertEqual(2, code, out)
        self.assertIn("expected at least 2", out)

    def test_update_refuses_a_partial_measure(self) -> None:
        argv = ["update", "--root", self.repo, "--paths", os.path.join(self.repo, "README")]
        said = io.StringIO()
        with contextlib.redirect_stderr(said):
            self.assertEqual(2, py_types.main(argv))
        self.assertIn("--paths judges only some files", said.getvalue())


class PythonEnvironment(TypesGate):
    registry_extra = "setting\tpyright-python-env\techo ignored; echo /venv/bin\n"

    def test_the_last_line_of_the_command_is_pyrights_python_directory(self) -> None:
        self.run_gate("check", diagnostics_of(*at("src/a.py", 2), analyzed=2))
        self.assertEqual("/venv/bin", self.pyright.directory)

    def test_pyright_runs_with_that_directory_first_on_path_and_still_without_pythonpath(self) -> None:
        env = pyright_run.with_python_directory({"PATH": "/usr/bin", "PYTHONPATH": "/lib"}, "/venv/bin")
        self.assertEqual({"PATH": "/venv/bin" + os.pathsep + "/usr/bin"}, env)
        self.assertEqual({"PATH": "/usr/bin"}, pyright_run.with_python_directory({"PATH": "/usr/bin", "PYTHONPATH": "/lib"}, ""))


class PythonEnvironmentFailing(TypesGate):
    registry_extra = "setting\tpyright-python-env\tfalse\n"

    def test_a_failing_command_leaves_path_as_it_is(self) -> None:
        self.run_gate("check", diagnostics_of(*at("src/a.py", 2), analyzed=2))
        self.assertEqual("", self.pyright.directory)
