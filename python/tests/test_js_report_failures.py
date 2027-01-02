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

FACTS = pathlib.Path(__file__).resolve().parents[2] / "node" / "js-quality" / "facts.js"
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


if __name__ == "__main__":
    unittest.main()
