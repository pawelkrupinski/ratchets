import assert from "node:assert/strict";
import { test } from "node:test";
import { factsOf, isFolded, languageGroups, languageSlices, totalOf } from "../src/byLanguage.ts";
import { summarizeTable } from "../src/baselines.ts";
import { nodeGit } from "../src/git.ts";
import { keyFiles } from "../src/keyFiles.ts";
import { JVM_LANGUAGE, MEASUREMENT, UNKNOWN_LANGUAGE, languageOfRow } from "../src/language.ts";
import type { LanguageFacts } from "../src/language.ts";
import { registryLanguages } from "../src/measure.ts";
import { repositoryWith } from "./fixtures.ts";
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

// One row of each class that was once "unknown" on a real page: extensionless scripts, directories, JVM names no package shape
// matches, module edges carrying the page's own note, a Python types table keyed by module name, and a measurement that is no code.
const TABLES: Array<{ path: string; languages: string[]; keys: string[] }> = [
  { path: "q/design-baseline.tsv", languages: ["Python", "Scala"], keys: ["bin/deploy:build", "bin/deploy", "lib/agentctl", "scripts/ci"] },
  { path: "q/coupling-baseline.tsv", languages: [JVM_LANGUAGE], keys: ["services", "models", "modules.webwiring.MovieControllerWiring", "io.example.api.wiring.*Wiring", "common->base (also held as the other kind)"] },
  { path: "q/types-baseline.tsv", languages: ["Python"], keys: ["alertclear", "alertroute"] },
  { path: "q/boot-cost-baseline.tsv", languages: [MEASUREMENT], keys: ["resolve", "boot-steady", "2"] },
];
const FILES: LanguageFacts["files"] = { "bin/deploy": { Python: 1 }, "lib/agentctl": { Python: 4, Shell: 1 }, "scripts/ci": { Shell: 3, Python: 1 } };

function tableRows(): string[] {
  return TABLES.flatMap((table) => table.keys.map((key) => `${table.path}: ${key}`));
}

test("every class of row once unknown has a language once its table declares one, and none without", () => {
  const facts: LanguageFacts = { labels: Object.fromEntries(TABLES.map((table) => [table.path, table.languages])), files: FILES };
  const without = tableRows().filter((row) => languageOfRow(row) === UNKNOWN_LANGUAGE);
  assert.ok(without.length >= 10, `the fixture must be unknown without a declaration (was ${without.length})`);
  assert.deepEqual(tableRows().filter((row) => languageOfRow(row, facts) === UNKNOWN_LANGUAGE), []);
  assert.equal(languageOfRow("q/design-baseline.tsv: scripts/ci", facts), "Python", "a directory takes the language of the files under it among the table's own: shell scripts are not Python's");
  assert.equal(languageOfRow("q/design-baseline.tsv: scripts/ci", { ...facts, files: { "scripts/ci": { Shell: 3 } } }), "Python", "none of its own: the table's first");
  assert.equal(languageOfRow("q/design-baseline.tsv: lib/agentctl", facts), "Python");
  assert.equal(languageOfRow("q/boot-cost-baseline.tsv: resolve", facts), MEASUREMENT);
  assert.equal(languageOfRow("q/coupling-baseline.tsv: common->base (also held as the other kind)", facts), JVM_LANGUAGE);
});

test("the page renders no unknown language group when every table declares its language", () => {
  const baseline = (keys: string[]) => `# X BASELINE\nlimit\tcognitive\t10\n${keys.map((key) => `cognitive\t${key}\t20\n`).join("")}`;
  const stats = {
    sha: SHA, onLibrary: true, pin: { kind: "none" as const, ref: null }, trackedFiles: {},
    tables: TABLES.map((table) => ({ ...summarizeTable(table.path, baseline(table.keys.map((key) => key.replace(" (also held as the other kind)", "")))), languages: table.languages })),
  };
  const points = [{ ...point("now", []), stats, keyFiles: FILES }];
  assert.ok(factsOf(points).labels["q/types-baseline.tsv"].includes("Python"));
  const groups = languageGroups(points, null).map((group) => group.language);
  assert.deepEqual(groups.filter((language) => language === UNKNOWN_LANGUAGE), []);
  assert.deepEqual(groups, ["JVM", MEASUREMENT, "Python"]);
});

test("the registry's table-language rows are read, and a script's #! line and a directory's files give a key its language", async () => {
  assert.deepEqual(registryLanguages("setting\tx\ty\ntable-language\tq/a.tsv\tPython, Scala\ntable-language\tq/b.tsv\tmeasurement\n"), { "q/a.tsv": ["Python", "Scala"], "q/b.tsv": ["measurement"] });
  const repo = repositoryWith({ "bin/tool": "#!/usr/bin/env python3\nprint(1)\n", "bin/run": "#!/bin/bash\n:\n", "bin/plain": "text\n", "lib/x/a.py": "", "lib/x/b.py": "", "lib/x/c.sh": "", "README": "" });
  const sha = (await nodeGit.run(repo, ["rev-parse", "HEAD"])).trim();
  const found = await keyFiles(nodeGit, repo, sha, ["bin/tool:main", "bin/run", "bin/plain", "lib/x", "a.py:f", "missing/dir", "x->y", "io.example.api"]);
  assert.deepEqual(found, { "bin/tool": { Python: 1 }, "bin/run": { Shell: 1 }, "lib/x": { Python: 2, Shell: 1 } });
});
