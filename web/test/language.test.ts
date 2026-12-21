import assert from "node:assert/strict";
import { test } from "node:test";
import { isFolded, languageGroups, languageSlices, totalOf } from "../src/byLanguage.ts";
import { summarizeTable } from "../src/baselines.ts";
import { JVM_LANGUAGE, UNKNOWN_LANGUAGE, languageOfRow } from "../src/language.ts";
import type { Point } from "../src/monitor.ts";
import { summaryHtml } from "../src/render.ts";
import { summaryRows } from "../src/view.ts";

const SHA = "a".repeat(40);

function point(label: string, tables: Array<[string, string]>, measured: Point["measured"] = null): Point {
  const stats = { sha: SHA, onLibrary: true, pin: { kind: "none" as const, ref: null }, trackedFiles: {}, tables: tables.map(([path, text]) => summarizeTable(path, text)) };
  return { label, sha: SHA, committedAt: null, stats, problem: null, ci: null, pin: null, measured };
}

const BASELINE = "# X BASELINE\nlimit\tcognitive\t10\ncognitive\tapi/A.scala:f\t20\ncognitive\tbin/x.py:g\t20\ncognitive\tweb/a.ts:h\t20\ncognitive\tweird\t20\ncognitive\tio.example.api\t20\n";
const EXCEPTIONS = "# X EXCEPTIONS\ncognitive\tbin/x.py:g\t2026-12-01\treason\n";

test("the language of a row: extension, JVM package or module edge, the gate's name, else unknown", () => {
  const cases: Array<[string, string]> = [
    ["g: api/src/A.scala:A.f", "Scala"], ["g: a/B.java", "Java"], ["g: x/y.py:main", "Python"], ["g: a.ts|b.ts", "TypeScript"], ["g: a/b.tsx", "TypeScript"],
    ["g: a.mjs", "JavaScript"], ["g: a.svelte", "Svelte"], ["g: x.sh", "Shell"], ["g: flake.nix", "Nix"], ["g: a.tf", "Terraform"], ["g: A.swift", "Swift"],
    ["g: A.kt", "Kotlin"], ["g: views/x.scala.html", "Twirl"], ["g: views/x.twirl", "Twirl"],
    ["g: io.example.api.config", JVM_LANGUAGE], ["g: api->common", JVM_LANGUAGE],
    ["shell gate: bin/check-nix-formatting", "Shell"], ["q/py-quality-baseline.tsv: bin/tool", "Python"], ["g: bin/tool", UNKNOWN_LANGUAGE], ["x.A", UNKNOWN_LANGUAGE],
  ];
  for (const [row, language] of cases) assert.equal(languageOfRow(row), language, row);
});

test("per-language sums equal the kind's totals, unattributable rows included as unknown", () => {
  const points = [point("now", [["q/b.tsv", BASELINE], ["q/e.tsv", EXCEPTIONS]]), point("a day ago", [["q/b.tsv", BASELINE]])];
  const [row] = summaryRows(points);
  const slices = languageSlices(points, "cognitive");
  assert.deepEqual(slices.map((entry) => entry.language), ["JVM", "Python", "Scala", "TypeScript", "unknown"]);
  const sum = (pick: (slice: (typeof slices)[number]["slice"]) => number) => slices.reduce((total, entry) => total + pick(entry.slice), 0);
  assert.equal(sum((slice) => slice.frozen.now), row.frozen.now);
  assert.equal(sum((slice) => slice.exceptions.now), row.exceptions.now);
  assert.equal(sum((slice) => slice.remaining.now ?? 0), row.remaining.now);
  assert.equal(slices.find((entry) => entry.language === UNKNOWN_LANGUAGE)?.slice.frozen.now, 1);
  const total = totalOf(slices.map((entry) => entry.slice), 1);
  assert.equal(total.remaining.now, row.remaining.now);
  assert.equal(total.frozen.now, row.frozen.now);
  assert.deepEqual(total.frozen.past.map((cell) => cell.state), row.frozen.past.map((cell) => cell.state));
  assert.deepEqual(total.exceptions.past.map((cell) => cell.text), row.exceptions.past.map((cell) => cell.text), "a day ago the exception did not exist: 1 fewer, the same in the sum");
});

test("folding: a language with 0 remaining is folded, more than 0 is open, not measured is open", () => {
  const all = "# X BASELINE\nlimit\tcognitive\t10\ncognitive\ta.py:f\t20\ncognitive\tb.scala:g\t20\n";
  const excepted = "# X EXCEPTIONS\ncognitive\ta.py:f\t2026-12-01\treason\n";
  const points = [point("now", [["q/b.tsv", all], ["q/e.tsv", excepted]]), point("a day ago", [["q/b.tsv", all]])];
  const groups = languageGroups(points, null);
  assert.deepEqual(groups.map((group) => [group.language, group.total.remaining.now, isFolded(group.total)]), [["Python", 0, true], ["Scala", 1, false]]);
  const html = summaryHtml({ name: "p", path: "/p", points, local: null, refreshedAt: null });
  const languageTable = html.split('class="summary languages"')[1];
  assert.match(languageTable, /<tbody class="group"><tr class="kind"><th><button[^>]*aria-expanded="false"[^>]*><\/button>Python</);
  assert.match(languageTable, /<tbody class="group open"><tr class="kind"><th><button[^>]*aria-expanded="true"[^>]*><\/button>Scala</);
  assert.ok(html.split('class="summary languages"')[0].includes('<tbody class="group"><tr class="kind">'), "per-kind rows start collapsed");
  const unmeasured = { library: "0", rows: [{ gate: "g", kind: "cognitive", limit: "10", measured: "could not measure: no file", pastLimit: "not measured", frozen: 2, exceptions: 1, remaining: null }] };
  const blind = languageGroups([point("now", [["q/b.tsv", all], ["q/e.tsv", excepted]], unmeasured), point("a day ago", [["q/b.tsv", all]])], null);
  assert.ok(blind.every((group) => group.total.remaining.now === null || group.total.unmeasuredKinds > 0));
  assert.ok(blind.every((group) => !isFolded(group.total)), "not measured is not 0");
});
