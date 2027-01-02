"""What the JS/TS report must not pass by: a checkout git cannot list is no "no checkout" (its untracked files would be measured as
the tree), and a file neither reading of JavaScript parses is said with the module reading's own error."""
from __future__ import annotations

import json
import os
import pathlib
import tempfile
import unittest
from unittest import mock

from node_report import make_repo, run_node_report
from ratchets import tool_process
from ratchets.js_tools import Toolchain
from test_js_report_measures import LIMITS

NODE = pathlib.Path(__file__).resolve().parents[2] / "node" / "js-quality"
FACTS = NODE / "facts.js"
# each reading of another tool's output given another shape: what it says
SHAPES = r"""
const { decodeReport } = require(process.argv[1] + '/clones');
const { decodeCruise } = require(process.argv[1] + '/coupling');
const { decodeSpans } = require(process.argv[1] + '/family_clones');
const said = (read) => { try { read(); return 'accepted'; } catch (error) { return error.message; } };
console.log(JSON.stringify([
  said(() => decodeReport({ duplicates: [{ tokens: 60 }] })),
  said(() => decodeCruise({ summary: {} })),
  said(() => decodeSpans([{ file: 'a.ts', end: 2 }])),
]));
"""
DRIVER = ("const { measureFacts } = require(process.argv[1]);\n"
          "const text = 'import a from \"b\";\\nconst x = ;\\n';\n"
          "console.log(JSON.stringify(measureFacts(['x.js'], new Map([['x.js', text]])).unparsed));\n")


class ReportFailuresTest(unittest.TestCase):
    def test_a_checkout_git_cannot_list_refuses_the_run(self) -> None:
        with tempfile.TemporaryDirectory() as work:
            repo = make_repo(work, {"src/a.js": "export const a = 1;\n"})
            # git is pointed at a source file as its index, which it cannot read
            with mock.patch.dict(os.environ, {"GIT_INDEX_FILE": os.path.join(repo, "src", "a.js")}):
                status, said, written = run_node_report(work, repo, LIMITS, "--area", "app:imports=src")
            self.assertEqual(status, 2, said)
            self.assertIn("ls-files", said)
            self.assertEqual(written, {})

    def test_an_unparsed_module_keeps_the_module_reading_s_error(self) -> None:
        toolchain = Toolchain.here()
        done = toolchain.runner.capture(tool_process.Command(["node", "-e", DRIVER, str(FACTS)], toolchain.node_env(toolchain.ensure())))
        self.assertEqual(done.code, 0, done.stderr)
        [unparsed] = json.loads(done.stdout)
        self.assertIn("Unexpected token ;", unparsed["why"])

    def test_another_tool_s_output_of_another_shape_is_refused_by_name(self) -> None:
        toolchain = Toolchain.here()
        done = toolchain.runner.capture(tool_process.Command(["node", "-e", SHAPES, str(NODE)], toolchain.node_env(toolchain.ensure())))
        self.assertEqual(done.code, 0, done.stderr)
        self.assertEqual(json.loads(done.stdout), [
            "jscpd report.duplicates[0].firstFile: not an object",
            "dependency-cruiser modules: not a list",
            "--spans[0].start: not a number",
        ])

    def test_a_package_json_of_another_shape_refuses_the_run(self) -> None:
        with tempfile.TemporaryDirectory() as work:
            repo = make_repo(work, {"src/a.js": "export const a = 1;\n", "package.json": "[]\n", "areas.tsv": "app\tproduction\tsrc\n"})
            status, said, _ = run_node_report(work, repo, LIMITS, "--areas", "areas.tsv")  # read from the checkout, where node runs
            self.assertEqual(status, 2, said)
            self.assertIn("package.json: not an object", said)


if __name__ == "__main__":
    unittest.main()
