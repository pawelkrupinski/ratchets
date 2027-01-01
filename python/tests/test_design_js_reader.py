"""THE DESIGN GATE'S OWN JS READER (no `design-modules js` row): the library's report over the checkout being measured, run for
real -- the production modules' facts (a .svelte file's script too), self-tests left out, and the same in the detached worktree
an introduction is measured in."""
from __future__ import annotations

import contextlib
import dataclasses
import io
import shutil
import unittest
from typing import Tuple

from ratchets import design_check
from ratchets import design_languages
from ratchets import rules_table
from scratch_git import ScratchRepositoryCase, entered_checkout

REGISTRY = "".join(line + "\n" for line in (
    "setting\tdesign-languages\tjs", "setting\tdesign-rules\tdesign-rules.tsv", "setting\tdesign-exemptions\texemptions.tsv",
    "table\texemptions.tsv\ttrailers=Design:effect", "quality-language\tjs\tareas=areas.tsv;baseline=quality/js.tsv"))
CLOCK = "export function now() { return Date.now(); }\n"
FILES = {
    "ratchets.tsv": REGISTRY, "design-rules.tsv": "", "exemptions.tsv": "",
    "areas.tsv": "app\tproduction\tweb/src !*.fixture.js\n",
    "web/src/App.svelte": "<script>\n  function tick() { return Date.now(); }\n</script>\n<p>{tick()}</p>\n",
    "web/src/time.js": CLOCK, "web/src/time.test.js": CLOCK,
}
SVELTE_ROW = "effect\tweb/src/App.svelte\t1\n"


@unittest.skipUnless(shutil.which("node") and shutil.which("npm"), "node and npm are needed to run the report")
class DesignJsReaderTest(ScratchRepositoryCase):
    def setUp(self) -> None:
        super().setUp()
        self.base = self.commit({**FILES, "package.json": '{"dependencies": {"svelte": "5"}}\n'}, "start")

    def gate(self, command: str) -> Tuple[int, str]:
        _, git, checkout = entered_checkout(self.repo)
        said = io.StringIO()
        with contextlib.redirect_stderr(said), contextlib.redirect_stdout(said):
            code = design_check.ratchet_of_gate(git, checkout, command, [])
        return code, said.getvalue()

    def test_the_production_modules_facts_are_judged_keyed_by_the_areas_paths(self) -> None:
        code, said = self.gate("update")
        self.assertEqual(0, code, said)
        baseline = self.text("quality/design-baseline.tsv")
        self.assertIn(SVELTE_ROW, baseline)
        self.assertIn("effect\tweb/src/time.js\t1\n", baseline)
        self.assertNotIn("time.test.js", baseline)
        self.assertEqual(0, self.gate("check")[0])

    def test_a_commit_is_measured_in_a_detached_worktree(self) -> None:
        _, git, checkout = entered_checkout(self.repo)
        registry = design_languages.with_js_sources(checkout.registry, checkout.files)
        run = design_check.Run(git, dataclasses.replace(checkout, registry=registry), {"js"},
                               rules_table.load(checkout.files, "design-rules.tsv"), [])
        rows = design_check.measured_at(run)(self.base)
        self.assertEqual(1, rows[("effect", "web/src/App.svelte")])

    def test_a_report_that_fails_could_not_measure(self) -> None:
        self.commit({"web/src/broken.js": "const = ;\n"}, "a file no parser reads")
        with self.assertRaises(ValueError):  # gate_run.run_in turns it into exit 2
            self.gate("check")


if __name__ == "__main__":
    unittest.main()
