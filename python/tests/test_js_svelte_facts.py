"""THE DESIGN FACTS OF A .SVELTE FILE (node/js-quality/facts.js), run for real: its `<script>` blocks alone, and no page global."""
from __future__ import annotations

import json
import os
import shutil
import unittest

from ratchets import tool_process
from ratchets.js_tools import Toolchain

DRIVER = ("const { measureFacts } = require(process.argv[1]);\nconst files = JSON.parse(process.argv[2]);\n"
          "console.log(JSON.stringify(measureFacts(Object.keys(files), new Map(Object.entries(files)))));\n")
SVELTE = ("<script>\n  let count = 0;\n  function bump() { count += 1; return Date.now(); }\n</script>\n"
          "<button onclick={() => fetch('/x')}>go</button>\n")


@unittest.skipUnless(shutil.which("node") and shutil.which("npm"), "node and npm are needed to run the extractor")
class SvelteFactsTest(unittest.TestCase):
    def test_a_svelte_files_scripts_have_design_facts_and_declare_no_global(self) -> None:
        toolchain = Toolchain.here()
        arguments = ["node", "-e", DRIVER, os.path.join(toolchain.sources, "facts.js"), json.dumps({"web/App.svelte": SVELTE})]
        done = toolchain.runner.capture(tool_process.Command(arguments, toolchain.node_env(toolchain.ensure())))
        self.assertEqual(0, done.code, done.stderr)
        [facts] = json.loads(done.stdout)["facts"]
        self.assertEqual({"clock": 1}, facts["effects"])
        self.assertEqual(["count"], facts["state"])
        self.assertEqual([], facts["globals"])
        self.assertEqual(["bump"], [f["name"] for f in facts["functions"]])


if __name__ == "__main__":
    unittest.main()
