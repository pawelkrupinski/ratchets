"""THE JS/TS FLAG, DURATION, SUPPRESSION, LOOP-QUERY AND HAND-JSON RULES (node/js-quality/flag_rules.js, usage_rules.js), run for
real: for each kind a shape that counts and its twin that does not."""
from __future__ import annotations

import unittest
from typing import Any, Dict

from test_js_source_rules import SourceRulesRun, tally

# kind -> (file -> one counted shape)
COUNTED = {
    "boolean-parameter": {
        "a.ts": "export function open(all: boolean) {}\n", "b.ts": "export class A { run(force?: boolean) {} }\n",
        "c.js": "export const f = (quiet = false) => quiet;\n", "d.js": "function f(on = true) {}\n",
        "e.ts": "class A { constructor(readonly live: boolean | null) {} }\n", "f.ts": "function f(a: boolean) {}\nexport { f };\n"},
    "default-boolean": {
        "a.ts": "function f(retry: boolean = off) {}\n", "b.js": "const f = (retry = true) => retry;\n",
        "c.ts": "export const g = () => [1].map((x, deep = false) => deep);\n"},
    "magic-duration": {
        "a.js": "setTimeout(go, 3000);\n", "b.js": "setInterval(go, 60 * 1000);\n", "c.js": "await sleep(500);\n",
        "d.js": "fetch(url, { signal: AbortSignal.timeout(5000) });\n", "e.ts": "const q = { staleTime: 30_000 };\n",
        "f.ts": "function f(timeoutMs = 250) {}\n", "g.js": "xhr.timeout = 8000;\n"},
    "suppress-warnings": {
        "a.js": "// eslint-disable-next-line no-alert\nalert(1);\n", "b.ts": "/* eslint-disable */\n", "c.ts": "// @ts-expect-error legacy\n",
        "d.ts": "// @ts-ignore\n", "e.svelte": "<!-- svelte-ignore a11y_autofocus -->\n<input autofocus />\n"},
    "loop-query": {
        "a.js": "async function f(ids) { for (const id of ids) { await api.get(id); } }\n",
        "b.js": "const f = (ids) => Promise.all(ids.map(async (id) => await api.get(id)));\n",
        "c.js": "async function f() { while (more) { page = await api.next(); } }\n",
        "d.js": "ids.forEach(async (id) => { await api.remove(id); });\n"},
    "hand-json": {
        "a.js": "const name = JSON.parse(text).name;\n", "b.ts": "const body = (await response.json()) as Wallet;\n",
        "c.js": "async function f() { const body = await r.json(); return body.items; }\n",
        "d.ts": "const body = await r.json().then((value) => value);\n",
        "e.ts": "const body = await r.json().then((value: Wallet) => value, () => undefined);\n",
        "f.ts": "const body = await r.json().catch((error: unknown) => fail(error));\n"},
}
TWINS = {
    "boolean-parameter": {
        "a.ts": "export class A { private run(force: boolean) {} #go(x = true) {} override set(on: boolean) {} }\n",
        "b.ts": "export const x = 1;\nfunction f(on: boolean) {}\n", "c.ts": "export function f({ open }: { open: boolean }) {}\n",
        "d.ts": "export function f() { [1].forEach((x) => { const g = (on: boolean) => on; }); }\n",
        "e.ts": "export function f(done: () => boolean, n = 1) {}\n"},
    "default-boolean": {
        "a.ts": "function f(retry: boolean, n = 1) {}\n", "b.svelte": "<script>\n  let { open = false } = $props();\n</script>\n",
        "c.js": "const f = ({ deep = false } = {}) => deep;\n"},
    "magic-duration": {
        "a.js": "const PollMs = 3000;\nsetTimeout(go, PollMs);\n", "b.js": "setTimeout(go, 0);\n", "c.js": "setTimeout(go, seconds * 1000);\n",
        "d.js": "const columns = { width: 30, count: 5 };\n", "e.js": "await sleep(backoff);\n"},
    "suppress-warnings": {
        "a.js": "// this says why eslint-disable is not used here\nconst a = 'eslint-disable';\n", "b.ts": "const x = 1; // see @ts-check\n"},
    "loop-query": {
        "a.js": "async function f() { const all = await api.list(); for (const x of all) { show(x); } }\n",
        "b.js": "async function f() { for (const x of await api.list()) { show(x); } }\n",
        "c.js": "async function f() { while (more) { await sleep(PollMs); } }\n",
        "d.js": "async function f() { for await (const x of stream) { show(x); } }\n",
        "e.js": "ids.forEach((id) => { queue.push(async () => { await api.remove(id); }); });\n"},
    "hand-json": {
        "a.js": "const wallet = Wallet.parse(JSON.parse(text));\n", "b.ts": "const wallet = decodeWallet(await response.json());\n",
        "c.js": "async function f() { const body = await r.json(); return walletSchema.parse(body); }\n",
        "d.js": "res.json({ ok: true });\n", "e.js": "const copy = JSON.stringify(x);\n",
        "f.ts": "const value: unknown = JSON.parse(text);\n", "g.ts": "const read = () => JSON.parse(text) as unknown;\n",
        "h.ts": "const body = await r.json().then((value: unknown) => value);\n",
        "i.ts": "const body = await r.json().then((value: unknown) => value, () => undefined);\n",
        "j.ts": "const load = () => r.json().then(function (value: unknown) { return value; });\n"},
}


class FlagRulesTest(SourceRulesRun):
    def test_each_counted_shape_is_one_finding_of_its_kind(self) -> None:
        got: Dict[str, Any] = {}
        for kind, files in COUNTED.items():
            report = self.read(files)
            got[kind] = (report["unparsed"], tally(report["findings"], kind))
        self.assertEqual({kind: ([], {name: 1 for name in files}) for kind, files in COUNTED.items()}, got)

    def test_each_twin_counts_nothing(self) -> None:
        got = {kind: tally(self.read(files)["findings"], kind) for kind, files in TWINS.items()}
        self.assertEqual({kind: {} for kind in TWINS}, got)

    def test_a_boolean_parameter_is_keyed_by_its_function(self) -> None:
        found = self.read({"a.ts": "export class Wallet { open(all: boolean, deep = false) {} }\n"})["findings"]
        self.assertEqual(["a.ts:Wallet.open"] * 2, [f["key"] for f in found if f["kind"] == "boolean-parameter"])


if __name__ == "__main__":
    unittest.main()
