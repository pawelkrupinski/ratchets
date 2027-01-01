"""THE JS/TS SOURCE RULES (node/js-quality/source_rules.js), run for real: for each kind a shape that counts and its twin that does
not."""
from __future__ import annotations

import json
import os
import shutil
import unittest
from collections import Counter
from typing import Any, Dict, List

from ratchets import tool_process
from ratchets.js_tools import Toolchain

DRIVER = ("const { sourceFindings } = require(process.argv[1]);\n"
          "const files = JSON.parse(process.argv[2]);\nconst texts = new Map(Object.entries(files));\n"
          "console.log(JSON.stringify({ ...sourceFindings(Object.keys(files), texts) }));\n")

# kind -> (file -> one counted shape), (file -> its twin that does not count)
COUNTED = {
    "swallowed-error": {
        "a.js": "try { go(); } catch {}\n", "b.js": "try { go(); } catch (e) {\n  // fine\n  ready = true;\n}\n",
        "c.js": "go().catch(() => {});\n", "d.js": "go().catch(() => null);\n", "e.js": "go().catch(noop);\n",
        "f.svelte": "<button onclick={() => go().catch(() => {})}>go</button>\n"},
    "partial-call": {
        "a.ts": "const x = y!;\n", "b.ts": "const x = y as Foo;\n", "c.ts": "const x = <Foo>y;\n",
        "d.ts": "const x = y as unknown as Foo;\n", "e.svelte": "<script lang=\"ts\">\n  const x = y!;\n</script>\n"},
    "string-id": {
        "a.ts": "function open(walletId: string) { return walletId; }\n", "b.ts": "class A { clientIds: string[] = []; }\n",
        "c.ts": "interface Wallet { ownerId: number | null }\n", "d.ts": "export const f = (txIds: Set<string>) => txIds;\n",
        "e.ts": "type Open = (walletId?: string) => void;\n"},
}
# no file unparsed, each counted once
ONCE_EACH: Dict[str, Any] = {kind: ([], {name: 1 for name in files}) for kind, files in COUNTED.items()}
TWINS = {
    "swallowed-error": {
        "a.js": "try { go(); } catch (e) { show(e); }\n", "b.js": "try { go(); } catch { throw wrapped(); }\n",
        "c.js": "try { go(); } catch { console.warn('go'); }\n", "d.js": "try { go(); } catch { status = 'unavailable'; }\n",
        "e.js": "function f() { try { go(); } catch { return { ok: false }; } }\n", "f.js": "go().catch(report);\n", "g.js": "go().catch((e) => show(e));\n",
        "h.js": "go().then(() => {});\n", "i.js": "try { go(); } finally { done(); }\n"},
    "partial-call": {
        "a.ts": "const x = y as const;\n", "b.ts": "const x = y as unknown;\n", "c.ts": "let x!: string;\n",
        "d.ts": "const x = !y;\n", "e.ts": "import { a as b } from './a';\n", "f.ts": "const x = y satisfies Foo;\n"},
    "string-id": {
        "a.ts": "function open(walletId: WalletId, id: string, valid: string, testId: string) {}\n",
        "b.ts": "interface WalletResponse { walletId: string }\n", "api/wallet.ts": "interface Wallet { walletId: string }\n",
        "c.ts": "const walletId: string = row.id;\n", "d.js": "function open(walletId) { return walletId; }\n"},
}


def tally(findings: List[Dict[str, Any]], kind: str) -> Dict[str, int]:
    return dict(Counter(finding["file"] for finding in findings if finding["kind"] == kind))


@unittest.skipUnless(shutil.which("node") and shutil.which("npm"), "node and npm are needed to run the rules")
class SourceRulesRun(unittest.TestCase):
    """Running the rules over a scratch set of files."""

    def read(self, files: Dict[str, str]) -> Any:
        toolchain = Toolchain.here()
        command = tool_process.Command(["node", "-e", DRIVER, os.path.join(toolchain.sources, "source_rules.js"), json.dumps(files)], toolchain.node_env(toolchain.ensure()))
        done = toolchain.runner.capture(command)
        self.assertEqual(0, done.code, done.stderr)
        return json.loads(done.stdout)


class SourceRulesTest(SourceRulesRun):
    def test_each_counted_shape_counts_once(self) -> None:
        self.assertEqual(ONCE_EACH, {kind: self.counts(files, kind) for kind, files in COUNTED.items()})

    def test_no_twin_counts(self) -> None:
        expected: Dict[str, Any] = {kind: ([], {}) for kind in TWINS}
        self.assertEqual(expected, {kind: self.counts(files, kind) for kind, files in TWINS.items()})

    def counts(self, files: Dict[str, str], kind: str) -> Any:
        """(the files not parsed, each file's findings of `kind`)."""
        found = self.read(files)
        return found["unparsed"], tally(found["findings"], kind)


if __name__ == "__main__":
    unittest.main()
