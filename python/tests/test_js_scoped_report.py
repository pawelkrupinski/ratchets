"""The node report over a SCOPED areas file, run for real (node, and the library's pinned tools, installed once per lock into the
tool cache: the first run of a machine installs them): a .svelte file's functions, markup handlers and imports, a path `!glob`, an
`alias` row, the `fanout` / `distance` / `parameters` rows, the coverage refusals. The other tests fake the node run."""
from __future__ import annotations

import json
import os
import pathlib
import shutil
import tempfile
import unittest
from typing import Dict, List, Tuple

from ratchets import tool_process
from ratchets.js_tools import Toolchain
from scratch_git import commit_all, scratch_repo

AREAS = ("# scoped\napp\tproduction\tweb/src !*.test.*\nshared\tproduction\tshared\nunit-tests\treport\tweb/src\n"
         "alias\t@lib/shared\tshared\n")
LIMITS = {"cognitive": 10, "cyclomatic": 10, "innerDefs": 2, "lines": 50, "fileLines": 500, "fanOut": 1, "distance": 0.2,
          "distanceMinModules": 8, "parameters": 6}
SAVE = "function save(a, b, c, d, e, f, g, h) {\n  return [a, b, c, d, e, f, g, h];\n}\n"
APP = ("<script>\n  import { plus } from '@lib/shared/util.js';\n  import Child from './Child.svelte';\n" + "  " + SAVE.replace("\n", "\n  ")
       + "\n</script>\n<button onclick={() => save(plus(1), 2, 3, 4, 5, 6, 7, 8)}>go</button>\n<Child />\n<style lang=\"scss\">\n  button { color: red; }\n</style>\n")
FILES = {
    "areas.tsv": AREAS,
    "package.json": '{"name": "fixture", "dependencies": {"svelte": "5"}}\n',  # the compiled .svelte imports `svelte/internal/*`
    "shared/util.js": "export const plus = (a) => a + 1;\n",
    "web/src/Child.svelte": "<script>\n  let { name = 'x' } = $props();\n</script>\n<p>{name}</p>\n",
    "web/src/App.svelte": APP,
    "web/src/App.test.js": "import { test } from 'vitest';\ntest('a', () => {});\n",
}


def make_repo(work: str, files: Dict[str, str]) -> str:
    """A scratch repository under `work` holding `files`, committed; its path."""
    repo = scratch_repo(os.path.join(work, "repo"))
    for name, text in files.items():
        os.makedirs(os.path.dirname(os.path.join(repo, name)), exist_ok=True)
        with open(os.path.join(repo, name), "w", encoding="utf-8") as handle:
            handle.write(text)
    commit_all(repo, "files")
    return repo


def run_report(work: str, files: Dict[str, str], limits: Dict[str, float] = LIMITS) -> Tuple[int, str, Dict[str, str]]:
    """(the node exit status, its stderr, the files it wrote by name) of the production-only report over `files`."""
    toolchain = Toolchain.here()
    repo = make_repo(work, files)
    limits_file, out = os.path.join(work, "limits.json"), os.path.join(work, "out")
    with open(limits_file, "w", encoding="utf-8") as handle:
        json.dump(limits, handle)
    argv = ["node", toolchain.report_script(), "--root", repo, "--out", out, "--areas", os.path.join(repo, "areas.tsv"),
            "--limits", limits_file, "--production-only"]
    done = toolchain.runner.capture(tool_process.Command(argv, toolchain.node_env(toolchain.ensure()), cwd=repo))
    written = {name: pathlib.Path(out, name).read_text(encoding="utf-8") for name in os.listdir(out)} if os.path.isdir(out) else {}
    return done.code, done.stderr, written


def rows_of(text: str) -> List[Tuple[str, ...]]:
    return [tuple(line.split("\t")) for line in text.splitlines()]


@unittest.skipUnless(shutil.which("node") and shutil.which("npm"), "node and npm are needed to run the report")
class ScopedReportTest(unittest.TestCase):
    def setUp(self) -> None:
        self.work = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.work, True)

    def test_a_svelte_file_is_measured_with_its_markup_handlers_imports_and_alias(self) -> None:
        code, said, written = run_report(self.work, FILES)
        self.assertEqual(0, code, said)
        rows = rows_of(written["over-limit.tsv"])
        self.assertIn(("parameters", "web/src/App.svelte:save", "8"), rows)
        self.assertIn(("fanout", "web/src/App.svelte", "2"), rows)  # Child.svelte and, through the alias, shared/util.js
        self.assertIn(("limit", "parameters", "6"), rows)
        self.assertIn("web/src/App.svelte\t", written["functions.tsv"])
        self.assertIn("onclick handler", written["functions.tsv"])
        self.assertNotIn("App.test.js", written["functions.tsv"])  # the `!glob` and --production-only
        self.assertEqual("area\ttype\tpresent\tscanned\tunparsed", written["coverage.tsv"].splitlines()[0])

    def test_an_import_nothing_explains_could_not_measure(self) -> None:
        broken = {**FILES, "web/src/Child.svelte": "<script>\n  import x from 'nowhere/x.js';\n</script>\n<p>{x}</p>\n"}
        code, said, _ = run_report(self.work, broken)
        self.assertEqual(2, code)
        self.assertIn("an import no file, package or alias row explains: web/src/Child.svelte: nowhere/x.js", said)

    def test_an_area_path_holding_no_source_file_could_not_measure(self) -> None:
        code, said, _ = run_report(self.work, {**FILES, "areas.tsv": AREAS + "extra\tproduction\tmissing/dir\n"})
        self.assertEqual(2, code)
        self.assertIn("no source file under missing/dir", said)

    def test_a_scoped_run_without_a_parameters_limit_is_refused(self) -> None:
        code, said, _ = run_report(self.work, FILES, {k: v for k, v in LIMITS.items() if k != "parameters"})
        self.assertEqual(2, code)
        self.assertIn("no limit parameters", said)


if __name__ == "__main__":
    unittest.main()
