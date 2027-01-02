"""THE DESIGN FACTS OF A .SVELTE FILE (node/js-quality/facts.js), run for real: its `<script>` blocks alone, and no page global."""
from __future__ import annotations

import json
import os
import shutil
import unittest
from typing import Any, Dict

from ratchets import tool_process
from ratchets.js_tools import Toolchain

DRIVER = ("const { measureFacts } = require(process.argv[1]);\nconst files = JSON.parse(process.argv[2]);\n"
          "console.log(JSON.stringify(measureFacts(Object.keys(files), new Map(Object.entries(files)))));\n")
# writes to a variable of each component instance, and (`shared`, `cache`) to one of the module: the latter alone is state.
# `label` is declared by both scripts: an instance function writes its own.
BOTH = """<script %s lang="ts">
  let shared = $state(0);
  const cache = new Map<string, number>();
  let label = '';
  export function reset() { shared = 0; }
</script>
<script lang="ts">
  let n = $state(0);
  let label = '';
  const seen = new Set<string>();
  function inc() { n++; label = 'x'; seen.add(label); }
  function remember(key: string) { cache.set(key, n); }
</script>
"""
SVELTE = ("<script>\n  let count = 0;\n  function bump() { count += 1; return Date.now(); }\n</script>\n"
          "<button onclick={() => fetch('/x')}>go</button>\n")


@unittest.skipUnless(shutil.which("node") and shutil.which("npm"), "node and npm are needed to run the extractor")
class SvelteFactsTest(unittest.TestCase):
    def facts(self, files: Dict[str, str]) -> Dict[str, Any]:
        toolchain = Toolchain.here()
        arguments = ["node", "-e", DRIVER, os.path.join(toolchain.sources, "facts.js"), json.dumps(files)]
        done = toolchain.runner.capture(tool_process.Command(arguments, toolchain.node_env(toolchain.ensure())))
        self.assertEqual(0, done.code, done.stderr)
        return {facts["path"]: facts for facts in json.loads(done.stdout)["facts"]}

    def test_a_svelte_files_scripts_have_design_facts_and_declare_no_global(self) -> None:
        facts = self.facts({"web/App.svelte": SVELTE})["web/App.svelte"]
        self.assertEqual({"clock": 1}, facts["effects"])
        self.assertEqual([], facts["state"])
        self.assertEqual([], facts["globals"])
        self.assertEqual(["bump"], [f["name"] for f in facts["functions"]])

    def test_an_instance_scripts_own_top_level_writes_a_module_scripts_variable(self) -> None:
        component = ("<script module>\n  let instances = 0;\n  let untouched = 0;\n</script>\n"
                     "<script>\n  const id = `field-${instances++}`;\n  let own = 0;\n  own = untouched;\n</script>\n")
        self.assertEqual(["instances"], self.facts({"web/Field.svelte": component})["web/Field.svelte"]["state"])

    def test_only_a_module_scripts_variables_are_module_state(self) -> None:
        counter = "let n = $state(0);\nexport function inc() { n++; }\n"
        found = self.facts({"web/Module.svelte": BOTH % "module", "web/Context.svelte": BOTH % 'context="module"',
                            "web/count.svelte.ts": counter, "web/count.svelte.js": counter})
        self.assertEqual({"web/Module.svelte": ["cache", "shared"], "web/Context.svelte": ["cache", "shared"],
                          "web/count.svelte.ts": ["n"], "web/count.svelte.js": ["n"]},
                         {path: facts["state"] for path, facts in found.items()})


if __name__ == "__main__":
    unittest.main()
