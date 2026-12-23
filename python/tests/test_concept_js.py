"""THE CONCEPT MEASURE over JS/TS/Svelte (node/js-quality/concept_units.js through concept_js.py, then concept_groups.py): the
shapes it must match and must not, rewritten with neutral names from pairs found while calibrating. Skipped where node or npm
are absent (the reader runs under the pinned toolchain)."""
from __future__ import annotations

import os
import shutil
import unittest
from typing import Dict, List

from ratchets import concept_groups, concept_js, js_tools
from ratchets.concept_units import Unit
from test_family_js import project

# two query-string builders: one in a transport, one in a shared helper, other names and one guard more
QUERY_A = """export function buildQuery(params) {
  const parts = [];
  for (const [key, value] of Object.entries(params || {})) {
    if (value === undefined || value === null || value === '') continue;
    parts.push(`${encodeURIComponent(key)}=${encodeURIComponent(String(value))}`);
  }
  return parts.length ? `?${parts.join('&')}` : '';
}
"""
QUERY_B = """export function queryString(options: Record<string, unknown>): string {
  const pieces: string[] = [];
  for (const [name, item] of Object.entries(options || {})) {
    if (item === undefined || null === item || item === '') continue;
    pieces.push(`${encodeURIComponent(name)}=${encodeURIComponent(String(item))}`);
  }
  return pieces.length ? `?${pieces.join('&')}` : '';
}
"""
# a Svelte screen loading a list the same way another screen does, inside a <script> block
LOAD = """  async function loadAddresses(id) {
    loading = true;
    try {
      const response = await api.get(`/clients/${id}/addresses`);
      addresses = response.items.filter((entry) => entry.active).map((entry) => entry.address);
    } catch (error) {
      failure = error.message || 'could not load';
    } finally {
      loading = false;
    }
  }
"""
SVELTE = "<script>\n  let loading = false;\n" + LOAD + "</script>\n\n<p>{loading}</p>\n"
# accessors of different fields: alike by shape, too small to be a concept
ACCESSORS = """export class Account {
  get name() { return this.data.name; }
  get owner() { return this.data.owner; }
  get created() { return this.data.created; }
}
"""


def read(case: unittest.TestCase, sources: Dict[str, str]) -> List[Unit]:
    made = project(case, sources)
    return concept_js.units(js_tools.Toolchain.here(), made.files, made.directory, sorted(sources))


@unittest.skipUnless(shutil.which("node") and shutil.which("npm"), "node and npm are needed to run the reader")
class JsConcepts(unittest.TestCase):
    def test_two_query_builders_typed_and_untyped_are_one_concept(self) -> None:
        [group] = concept_groups.groups(read(self, {"a/transport.js": QUERY_A, "b/query.ts": QUERY_B}))
        self.assertEqual(["a/transport.js:buildQuery", "b/query.ts:queryString"], [f"{u.file}:{u.name}" for u in group.members])
        self.assertTrue(group.pairs[0].why.startswith("same shape after renaming"), group.pairs[0].why)

    def test_a_svelte_script_is_read_with_its_lines(self) -> None:
        units = read(self, {"Screen.svelte": SVELTE, "other.js": LOAD.replace("loadAddresses", "loadKeys")})
        [group] = concept_groups.groups(units)
        self.assertEqual([("Screen.svelte", 3), ("other.js", 1)], [(u.file, u.start) for u in group.members])

    def test_the_pinned_typescript_is_read_even_when_the_checkout_holds_one_that_fails(self) -> None:
        """A library checkout inside a consumer (a submodule) sits below that consumer's node_modules, which node searches first."""
        made = project(self, {"a/transport.js": QUERY_A, "node_modules/typescript/index.js": "throw new Error('the consumer typescript');\n",
                              "node_modules/typescript/package.json": '{"name": "typescript", "main": "index.js"}\n'})
        vendored = os.path.join(made.directory, "vendor", "ratchets-js-quality")
        shutil.copytree(js_tools.SOURCES, vendored, ignore=shutil.ignore_patterns("node_modules"))
        toolchain = js_tools.Toolchain(made.files, js_tools.Toolchain.here().runner, js_tools.Toolchain.here().env, vendored)
        self.assertEqual(["buildQuery"], [unit.name for unit in concept_js.units(toolchain, made.files, made.directory, ["a/transport.js"])])

    def test_accessors_are_no_concept(self) -> None:
        self.assertEqual([], concept_groups.groups(read(self, {"account.ts": ACCESSORS})))

    def test_a_source_that_does_not_parse_is_unreadable(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "not measured"):
            read(self, {"a/transport.js": QUERY_A, "b/broken.ts": QUERY_B.replace("): string {", "): string {{")})

    def test_member_names_are_kept_and_bound_names_are_placeholders(self) -> None:
        [unit] = read(self, {"one.js": "function f(a) { const b = a.size + 1; return b * a.size; }\n"})
        self.assertIn(".size", unit.shape)
        self.assertEqual(("a", "b"), unit.bound)
        self.assertNotIn("a", unit.shape)


if __name__ == "__main__":
    unittest.main()
