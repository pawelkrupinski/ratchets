import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import { fileState } from "../src/state.ts";
import { summarizeTable } from "../src/baselines.ts";
import { ghCi, newestPerSeries } from "../src/ci.ts";
import type { CiSource } from "../src/ci.ts";
import type { Library } from "../src/library.ts";
import { importConsumers, parseWebConfig } from "../src/config.ts";
import { nodeGit } from "../src/git.ts";
import { Monitor } from "../src/monitor.ts";
import type { Point, ProjectState, StateStore } from "../src/monitor.ts";
import { configFile, libraryRepository } from "../src/paths.ts";
import { measureCommit } from "../src/measure.ts";
import { viewPin } from "../src/library.ts";
import { carryForward } from "../src/carry.ts";
import { measuredRows } from "../src/results.ts";
import { pinText, renderPage, summaryHtml } from "../src/render.ts";
import { summaryRows } from "../src/view.ts";
import { readZip } from "../src/zip.ts";
import { EXCEPTION_TABLE, FROZEN_TABLE, repositoryWith, resultsDocument, zipOf } from "./fixtures.ts";

const SHA = "a".repeat(40);
const NO_LIBRARY: Library = { releases: async () => [], tagAt: async () => null };

function pointWith(label: string, tables: Array<[string, string]>, sha = SHA): Point {
  const stats = { sha, onLibrary: true, pin: { kind: "none" as const, ref: null }, trackedFiles: {}, tables: tables.map(([path, text]) => summarizeTable(path, text)) };
  return { label, sha, committedAt: null, stats, problem: null, ci: null, pin: null, measured: null };
}

test("a fixture with 3 frozen and 2 exception rows shows 3 and 2, never a sum", () => {
  const now = pointWith("now", [["q/baseline.tsv", FROZEN_TABLE], ["q/exceptions.tsv", EXCEPTION_TABLE]]);
  const [row] = summaryRows([now, { ...now, label: "a day ago" }, { ...now, label: "a week ago" }]);
  assert.equal(row.kind, "cognitive");
  assert.equal(row.frozen.now, 3);
  assert.equal(row.exceptions.now, 2);
  const html = summaryHtml({ name: "p", path: "/p", points: [now, now, now], local: null, refreshedAt: null });
  assert.match(html, /<td class="now frozen"><a [^>]*>3<\/a><\/td>/);
  assert.match(html, /<td class="now exceptions"><a [^>]*>2<\/a><\/td>/);
});

test("a key held both frozen and as an exception is counted in both and noted", () => {
  const both = "# THE X BASELINE\ncognitive\tc.py:k\t9\n";
  const now = pointWith("now", [["q/baseline.tsv", both], ["q/exceptions.tsv", EXCEPTION_TABLE]]);
  const [row] = summaryRows([now, now, now]);
  assert.deepEqual([row.frozen.now, row.exceptions.now, row.both.length], [1, 2, 1]);
});

test("the local main shows next to the CI number only when it differs", () => {
  const now = pointWith("now", [["q/baseline.tsv", FROZEN_TABLE]]);
  const seven = FROZEN_TABLE + "cognitive\te.py:a\t20\ncognitive\te.py:b\t20\ncognitive\te.py:c\t20\ncognitive\te.py:d\t20\n";
  const differing = pointWith("local main", [["q/baseline.tsv", seven]], "b".repeat(40));
  const same = pointWith("local main", [["q/baseline.tsv", FROZEN_TABLE]], "b".repeat(40));
  const project = { name: "p", path: "/p", points: [now, now, now], refreshedAt: null };
  assert.match(summaryHtml({ ...project, local: differing }), /local main bbbbbbbb: 7/);
  assert.doesNotMatch(summaryHtml({ ...project, local: same }), /local main/);
});

test("config rows: projects, settings, defaults and errors", () => {
  const text = "*\tport\t9000\nalpha\tpath\t~/a\nalpha\tbranch\ttrunk\nbeta\tpath\t/b\nbeta\tci-artifact\tr-{sha}\n";
  const config = parseWebConfig(text, "/home/u");
  assert.equal(config.settings.port, 9000);
  assert.equal(config.settings.bind, "127.0.0.1");
  assert.deepEqual(config.projects.map((project) => [project.name, project.path, project.branch, project.ciArtifact]),
    [["alpha", "/home/u/a", "trunk", "ratchets-results-{sha}"], ["beta", "/b", null, "r-{sha}"]]);
  assert.throws(() => parseWebConfig("alpha\tcolour\tred\n", "/h"), /unknown key/);
  assert.throws(() => parseWebConfig("alpha\tbranch\tmain\n", "/h"), /no path row/);
  assert.equal(importConsumers("*\troot\t~/x\nc\trepo\t~/c\nc\tpin\tsubmodule v\n", "/h").projects[0].path, "/h/c");
});

test("the library's tags come from RATCHETS_WEB_LIBRARY, else the checkout the page runs from", () => {
  assert.equal(libraryRepository({ RATCHETS_WEB_LIBRARY: "/data/library.git" }, "/checkout"), "/data/library.git");
  assert.equal(libraryRepository({}, "/checkout"), "/checkout");
});

test("the config file comes from the flag, the environment, XDG_CONFIG_HOME, then the home", () => {
  assert.equal(configFile({}, ["--config", "/x.tsv"], "/h"), "/x.tsv");
  assert.equal(configFile({ RATCHETS_WEB_CONFIG: "/e.tsv" }, [], "/h"), "/e.tsv");
  assert.equal(configFile({ XDG_CONFIG_HOME: "/xdg" }, [], "/h"), "/xdg/ratchets/web.tsv");
  assert.equal(configFile({}, [], "/h"), "/h/.config/ratchets/web.tsv");
});

test("a zip's deflated entries read back", () => {
  const files = readZip(zipOf({ "q/a.tsv": "one\n", "q/b.tsv": "two\n" }));
  assert.equal(files.get("q/b.tsv")?.toString(), "two\n");
});

const project = parseWebConfig("p\tpath\t/p\n", "/h").projects[0];

test("gh CI: results, not finished, no artifact, unavailable and an unsupported host", async () => {
  const artifacts = JSON.stringify({ artifacts: [{ id: 7, expired: false, workflow_run: { id: 99 } }] });
  const reply = (body: string, zip?: Buffer) => async (path: string) => (path.includes("/zip") && zip ? zip : Buffer.from(body));
  const remote = "git@github.com:o/r.git";
  const ok = await ghCi(reply(artifacts, zipOf({ "ratchets-results.json": JSON.stringify(resultsDocument()) }))).results(project, remote, SHA);
  assert.deepEqual([ok.state, ok.runUrl, ok.results?.gates.length], ["ok", "https://github.com/o/r/actions/runs/99", 2]);
  const newer = await ghCi(reply(artifacts, zipOf({ "ratchets-results.json": JSON.stringify(resultsDocument(4)) }))).results(project, remote, SHA);
  assert.deepEqual([newer.state, newer.results], ["unreadable", null]);
  assert.match(newer.detail, /version 4/);
  const second = await ghCi(reply(artifacts, zipOf({ "ratchets-results.json": JSON.stringify(resultsDocument(2)) }))).results(project, remote, SHA);
  assert.equal(second.state, "ok", "version 2 adds a gate's languages; the page reads it as it reads version 1");
  const tablesOnly = await ghCi(reply(artifacts, zipOf({ "q/baseline.tsv": FROZEN_TABLE }))).results(project, remote, SHA);
  assert.equal(tablesOnly.state, "unreadable");
  const none = JSON.stringify({ artifacts: [] });
  const running = async (path: string) => Buffer.from(path.includes("/runs?") ? JSON.stringify({ workflow_runs: [{ status: "in_progress" }] }) : none);
  assert.equal((await ghCi(running).results(project, remote, SHA)).state, "not-finished");
  const finished = async (path: string) => Buffer.from(path.includes("/runs?") ? JSON.stringify({ workflow_runs: [{ status: "completed" }] }) : none);
  assert.equal((await ghCi(finished).results(project, remote, SHA)).state, "no-artifact");
  const broken = async (): Promise<Buffer> => { throw new Error("gh: not logged in"); };
  assert.equal((await ghCi(broken).results(project, remote, SHA)).state, "unavailable");
  assert.equal((await ghCi(broken).results(project, "https://gitlab.example/o/r.git", SHA)).state, "unsupported");
});

test("two made-up projects and one off the library render as their tabs, CI-sourced and local-only", async () => {
  const library = { "ratchets.tsv": "setting\tdesign-rules\tq/rules.tsv\n", "q/baseline.tsv": FROZEN_TABLE, "q/exceptions.tsv": EXCEPTION_TABLE };
  const alpha = repositoryWith(library);
  const beta = repositoryWith(library);
  const gamma = repositoryWith({ "README.md": "nothing here\n" });
  const fakeCi: CiSource = {
    ...NO_EARLIER,
    async results(candidate) {
      return candidate.name === "alpha"
        ? { state: "ok", detail: "2 gates measured in CI", runUrl: "https://ci.example/run/1", results: resultsDocument() }
        : { state: "no-artifact", detail: "no CI run for this commit", runUrl: null, results: null };
    },
  };
  const text = `alpha\tpath\t${alpha}\nbeta\tpath\t${beta}\ngamma\tpath\t${gamma}\n`;
  const store = new Map<string, unknown>();
  const monitor = new Monitor({
    git: nodeGit,
    cache: { get: async (key) => store.get(key) ?? null, put: async (key, value) => void store.set(key, value) },
    state: memoryState(),
    ci: fakeCi,
    library: NO_LIBRARY,
    readConfig: async () => parseWebConfig(text, "/h"),
    fiveMinuteLoad: () => 0,
    now: () => Date.now() + 8 * 24 * 3_600_000,
    version: "test",
  });
  await monitor.refresh();
  const html = renderPage({ ...monitor.snapshot(), libraryVersion: "test" });
  assert.equal((html.match(/<section class="tab"/g) ?? []).length, 4, "overview plus three projects");
  const [alphaHtml, betaHtml, gammaHtml] = ["alpha", "beta", "gamma"].map((name) => html.split(`id="tab-${name}"`)[1].split("<section")[0]);
  assert.match(alphaHtml, /<td class="now frozen"><a [^>]*>4<\/a>/);
  assert.match(alphaHtml, /https:\/\/ci\.example\/run\/1/);
  assert.match(alphaHtml, /measured in CI <small>source: CI, measured by library 0\.23\.0/);
  assert.match(alphaHtml, /<th>complexity<\/th><th>cognitive<\/th><td class="now">15<\/td><td class="now">6 \(sum 150\)<\/td><td class="now">4<\/td>/);
  assert.match(alphaHtml, /<td class="now unmeasured">could not measure: no file target\/coupling\/rows\.tsv<\/td><td class="now">not measured<\/td>/);
  assert.match(alphaHtml, /q\/baseline\.tsv <small>frozen, source: <a [^>]*>CI<\/a>/);
  assert.doesNotMatch(betaHtml, /measured in CI/);
  assert.match(alphaHtml, /<tr class="kind"><th>(?:<button[^>]*><\/button>)?family<\/th>.*?<td class="now frozen">0<\/td>.*?<td class="now exceptions"><a [^>]*>1<\/a>/, "the whole exception table: family, a kind no gate counts, is kept");
  assert.match(betaHtml, /<td class="now frozen"><a [^>]*>3<\/a>/);
  assert.match(betaHtml, /CI: no CI run for this commit/);
  assert.match(betaHtml, /committed file/);
  assert.match(gammaHtml, /not on the library/);
});

const RELEASES = ["v0.16.0", "v0.17.0", "v0.18.0"];
const LIBRARY: Library = { releases: async () => RELEASES, tagAt: async (commit) => (commit === "c".repeat(40) ? "v0.16.0" : null) };

test("a pin is read from a submodule, a vendored copy, or neither, and counted against the releases", async () => {
  const submodule = repositoryWith({
    ".gitmodules": '[submodule "vendor/ratchets"]\n\tpath = vendor/ratchets\n\turl = https://example.test/o/ratchets.git\n',
  });
  execFileSync("git", ["update-index", "--add", "--cacheinfo", `160000,${"c".repeat(40)},vendor/ratchets`], { cwd: submodule });
  execFileSync("git", ["-c", "user.name=t", "-c", "user.email=t@e.test", "-c", "commit.gpgsign=false", "commit", "-q", "-m", "pin"], { cwd: submodule });
  const vendored = repositoryWith({ "vendor/ratchets/VENDORED.tsv": "tag\tv0.18.0\nsource\tx\n" });
  const bare = repositoryWith({ "README.md": "x\n" });
  const views = [];
  for (const repo of [submodule, vendored, bare]) {
    const stats = await measureCommit(nodeGit, repo, "HEAD");
    views.push(await viewPin(LIBRARY, stats.pin, RELEASES));
  }
  assert.deepEqual(views.map((view) => [view.kind, view.version, view.behind]), [["submodule", "v0.16.0", 2], ["vendored", "v0.18.0", 0], ["none", null, null]]);
  assert.equal(pinText(views[0]), "v0.16.0 (submodule) — 2 releases behind v0.18.0");
  assert.equal(pinText(views[1]), "v0.18.0 (vendored) — the latest release");
  assert.equal(pinText(views[2]), "not on the library");
});

test("the library's own checkout is the library: its tag, or its commit when no release names it", async () => {
  const own = repositoryWith({ "python/ratchets/config.py": "x = 1\n", "ratchets.tsv": "setting\tx\ty\n" });
  const stats = await measureCommit(nodeGit, own, "HEAD");
  assert.equal(stats.pin.kind, "self");
  const untagged = await viewPin(LIBRARY, stats.pin, RELEASES);
  assert.deepEqual([untagged.kind, untagged.behind], ["self", 0]);
  assert.equal(pinText(untagged), `this is the library: ${String(stats.pin.ref).slice(0, 8)}`);
  const tagged = await viewPin({ ...LIBRARY, tagAt: async () => "v0.18.0" }, stats.pin, RELEASES);
  assert.equal(pinText(tagged), "this is the library: v0.18.0");
});

test("the overview lists every project's pin and marks a change since a day ago", async () => {
  const now = { ...pointWith("now", []), pin: { kind: "vendored" as const, version: "v0.18.0", behind: 0, latest: "v0.18.0" } };
  const day = { ...now, label: "a day ago", pin: { ...now.pin, version: "v0.17.0", behind: 1 } };
  const week = { ...now, label: "a week ago" };
  const project = { name: "p", path: "/p", points: [now, day, week], local: null, refreshedAt: null };
  const html = renderPage({ projects: [project], staleSince: null, error: null, libraryVersion: "t" });
  const overview = html.split('id="tab-overview"')[1].split("</section>")[0];
  assert.match(overview, /v0\.18\.0 \(vendored\) — the latest release/);
  assert.match(overview, /class="rise">v0\.17\.0 \(vendored\) — 1 release behind v0\.18\.0/);
  assert.match(overview, /class="same">=/);
});

function ciPoint(label: string, document: ReturnType<typeof resultsDocument> | null): Point {
  const base = pointWith(label, [["q/baseline.tsv", FROZEN_TABLE], ["q/exceptions.tsv", EXCEPTION_TABLE]]);
  return { ...base, measured: document === null ? null : { library: document.library, rows: measuredRows(document) } };
}

function withUncovered(count: number) {
  const document = resultsDocument();
  const cognitive = document.gates[0].kinds.cognitive;
  const extra = Array.from({ length: count }, (_, index) => ({ key: `u${index}.py:u`, value: 50 }));
  cognitive.past_limit = [...(cognitive.past_limit ?? []), { key: "c.py:k", value: 26 }, ...extra];
  return document;
}

test("remaining = past the limit and in no exception row; frozen rows count, excepted rows do not", () => {
  const [row] = summaryRows([ciPoint("now", withUncovered(2)), ciPoint("a day ago", withUncovered(1)), ciPoint("a week ago", withUncovered(2))]);
  assert.equal(row.kind, "cognitive");
  assert.equal(row.remaining.now, 6, "the four frozen rows count, the two uncovered u rows count, c.py:k is excepted");
  assert.deepEqual(row.remaining.rows, ["a.py:f", "a.py:g", "b.py:h", "z.py:z", "u0.py:u", "u1.py:u"].map((key) => `complexity: ${key}`));
  assert.deepEqual(row.remaining.past.map((cell) => cell.state), ["differs", "same"]);
  assert.equal(row.remaining.past[0].delta, 1);
});

test("rows reported, not held, are their own figure: never in remaining, never dropped", () => {
  const document = resultsDocument(3);
  const cognitive = document.gates[0].kinds.cognitive;
  cognitive.reported_not_held = [{ key: "ios/AppTests/LedgerTests.swift:t", value: 40 }, { key: "ios/AppTests/Other.swift:u", value: 33 }];
  const [row] = summaryRows([ciPoint("now", document)]);
  assert.equal(row.remaining.now, 4, "the four frozen rows; the two not held are no remaining row");
  assert.deepEqual([row.notHeld.now, row.notHeld.rows], [2, ["complexity: ios/AppTests/LedgerTests.swift:t", "complexity: ios/AppTests/Other.swift:u"]]);
  const html = summaryHtml({ name: "p", path: "/p", points: [ciPoint("now", document)], local: null, refreshedAt: null });
  assert.match(html, /\+ <a href="#rows-p-cognitive-not-held">2<\/a> reported, not held/);
  assert.match(html, /<h4>cognitive: reported, not held \(2\)<\/h4><ul><li>complexity: ios\/AppTests\/LedgerTests.swift:t<\/li>/);
  const [older] = summaryRows([ciPoint("now", resultsDocument(2))]);
  assert.equal(older.notHeld.now, 0, "a version 2 document says nothing of it");
  assert.doesNotMatch(summaryHtml({ name: "p", path: "/p", points: [ciPoint("now", resultsDocument(2))], local: null, refreshedAt: null }), /reported, not held<\/span>/);
});

test("a kept family row keeps its component kinds: a family-bypass row of a kept root is no remaining row", () => {
  const document = resultsDocument(3);
  const gate = document.gates[0];
  gate.kinds["family-bypass"] = { limit: 0, measured: { rows: 2, total: 6 }, past_limit: [{ key: "x.Family", value: 4 }, { key: "y.Other", value: 2 }], kept_by_family: ["x.Family"], frozen: [], exceptions: [] };
  const [bypass] = summaryRows([ciPoint("now", document)]).filter((row) => row.kind === "family-bypass");
  assert.deepEqual(bypass.remaining.rows, ["complexity: y.Other"]);
  delete gate.kinds["family-bypass"].kept_by_family; // version 2: the page keeps every root a `family` exception row names
  const [older] = summaryRows([ciPoint("now", document)]).filter((row) => row.kind === "family-bypass");
  assert.deepEqual(older.remaining.rows, ["complexity: y.Other"]);
  gate.kinds["family-bypass"].kept_by_family = [];
  const [held] = summaryRows([ciPoint("now", document)]).filter((row) => row.kind === "family-bypass");
  assert.equal(held.remaining.now, 2, "a family past its row's limit is held again: its components remain");
});

test("remaining is unknown, never 0, where CI measured nothing or could not tell", () => {
  const kinds = summaryRows([ciPoint("now", withUncovered(1)), ciPoint("a day ago", null), ciPoint("a week ago", withUncovered(1))]);
  const derived = kinds.find((row) => row.kind === "cognitive")?.remaining.past[0];
  assert.equal(derived?.text, "3", "no CI results: the committed baseline's 3 rows, none excepted, derived and labelled so");
  assert.match(derived?.title ?? "", /derived from the commit's committed baselines/);
  const noLimit = withUncovered(1);
  noLimit.gates[0].kinds.cognitive.past_limit = null;
  const [legacy] = summaryRows([ciPoint("now", noLimit)]);
  assert.equal(legacy.remaining.now, 3, "measured but no past_limit (a library before 0.24.5): derived from the committed tables");
  assert.equal(legacy.remaining.source, "committed");
  const fanout = kinds.find((row) => row.kind === "fanout");
  assert.ok(fanout, "a kind only a could-not-measure gate names still has its row");
  assert.equal(fanout.remaining.now, null);
  const html = summaryHtml({ name: "p", path: "/p", points: [ciPoint("now", withUncovered(1)), ciPoint("a day ago", null), ciPoint("a week ago", null)], local: null, refreshedAt: null });
  assert.match(html, /<tr class="kind"><th>fanout<\/th><td class="now remaining unavailable">not measured<\/td>/);
  assert.match(html, /<tr class="kind"><th>(?:<button[^>]*><\/button>)?cognitive<\/th><td class="now remaining bad"><a [^>]*>5<\/a><\/td><td class="past differs"[^>]*>3 /);
});

test("a kind with frozen rows past its limit and none measured in this run is not measured, with its frozen count kept; others are unchanged", () => {
  const unmeasured = withUncovered(0);
  const cognitive = unmeasured.gates[0].kinds.cognitive;
  cognitive.measured = { rows: 0, total: 0 };
  cognitive.past_limit = [];
  const [row] = measuredRows(unmeasured).filter((each) => each.kind === "cognitive");
  assert.equal(row.measured, "not measured in this run (4 frozen)");
  assert.equal(row.pastLimit, "not measured");
  assert.equal(row.remaining, null);
  assert.equal(row.frozen, 4);
  const [kind] = summaryRows([ciPoint("now", unmeasured)]).filter((each) => each.kind === "cognitive");
  assert.equal(kind.remaining.now, null, "not 0 remaining");
  assert.equal(kind.remaining.source, "ci");
  const measuredToo = withUncovered(0).gates[0].kinds.cognitive;
  assert.equal(measuredRows({ ...unmeasured, gates: [{ ...unmeasured.gates[0], kinds: { cognitive: measuredToo } }] })[0].measured, "6 (sum 150)");
  const clean = withUncovered(0);
  clean.gates[0].kinds.cognitive = { ...cognitive, frozen: [], measured: { rows: 0, total: 0 }, past_limit: [] };
  assert.equal(measuredRows(clean)[0].remaining?.length, 0, "nothing frozen, nothing measured: a real 0");
});

test("per kind is the first section of a project tab and its first column group is remaining", () => {
  const point = ciPoint("now", withUncovered(1));
  const html = renderPage({ projects: [{ name: "p", path: "/p", points: [point, { ...point, label: "a day ago" }, { ...point, label: "a week ago" }], local: null, refreshedAt: null }], staleSince: null, error: null, libraryVersion: "test" });
  const tab = html.split('id="tab-p"')[1];
  assert.ok(tab.indexOf("per kind") < tab.indexOf("measured in CI"), "per kind comes before measured in CI");
  assert.match(tab, /<tr><th>kind<\/th><th>remaining now<\/th><th>a day ago<\/th><th>a week ago<\/th><th>frozen now<\/th>/);
  assert.match(tab, /remaining = rows past the limit not covered by an exception; frozen rows count/);
});

function memoryState(initial: ProjectState[] = []): StateStore & { saved: ProjectState[] } {
  const holder = { saved: initial, load: async () => holder.saved, save: async (projects: ProjectState[]) => void (holder.saved = projects) };
  return holder;
}

function monitorOver(text: string, load: number, state: StateStore, ci: CiSource): Monitor {
  const store = new Map<string, unknown>();
  return new Monitor({
    git: nodeGit,
    cache: { get: async (key) => store.get(key) ?? null, put: async (key, value) => void store.set(key, value) },
    state,
    ci,
    library: NO_LIBRARY,
    readConfig: async () => parseWebConfig(text, "/h"),
    fiveMinuteLoad: () => load,
    now: Date.now,
    version: "test",
  });
}

const NO_EARLIER = { artifacts: async () => [], document: async (): Promise<never> => { throw new Error("no artifact"); } };
const OK_CI: CiSource = { ...NO_EARLIER, async results() { return { state: "ok", detail: "2 gates", runUrl: null, results: resultsDocument() }; } };

test("a restart with a saved state shows it at once, with when it was measured", async () => {
  const repository = repositoryWith({ "ratchets.tsv": "setting\tdesign-rules\tq/rules.tsv\n", "q/baseline.tsv": FROZEN_TABLE });
  const text = `alpha\tpath\t${repository}\n`;
  const state = memoryState();
  await monitorOver(text, 0, state, OK_CI).refresh();
  assert.equal(state.saved.length, 1, "each project is saved after it is measured");
  const restarted = monitorOver(text, 0, state, OK_CI);
  assert.equal(restarted.snapshot().projects.length, 0);
  await restarted.restore();
  const snapshot = restarted.snapshot();
  assert.equal(snapshot.projects[0].name, "alpha");
  assert.equal(snapshot.restoredFrom, state.saved[0].refreshedAt);
  assert.match(renderPage({ ...snapshot, libraryVersion: "t" }), /showing the state saved by the previous run, measured \d{4}-/);
});

test("a busy machine still fills a never-measured commit from CI alone and measures nothing locally", async () => {
  const repository = repositoryWith({ "ratchets.tsv": "setting\tdesign-rules\tq/rules.tsv\n", "q/baseline.tsv": FROZEN_TABLE });
  const monitor = monitorOver(`alpha\tpath\t${repository}\n`, 99, memoryState(), OK_CI);
  await monitor.refresh();
  const [now] = monitor.snapshot().projects[0].points;
  assert.equal(now.problem, null);
  assert.equal(now.measured?.rows.length, 2, "CI's rows are read while busy");
  assert.equal(now.stats?.tables.some((table) => table.source.kind === "ci"), true);
  assert.equal(monitor.needsRetry(), true, "a busy round is retried soon");
  assert.notEqual(monitor.snapshot().staleSince, null);
});

test("the state file round-trips, and a malformed or other-version file is no state", async () => {
  const directory = mkdtempSync(join(tmpdir(), "ratchets-state-"));
  const path = join(directory, "sub", "state.json");
  const store = fileState(path);
  assert.deepEqual(await store.load(), [], "no file: no state");
  const project = { name: "p", path: "/p", points: [], local: null, refreshedAt: "2026-12-21T08:00:00.000Z" };
  await store.save([project]);
  assert.deepEqual(await store.load(), [project]);
  writeFileSync(path, "{not json");
  assert.deepEqual(await store.load(), [], "malformed");
  writeFileSync(path, JSON.stringify({ version: 99, projects: [project] }));
  assert.deepEqual(await store.load(), [], "another version");
});

test("a kind some gate counts, no baseline of the commit holds a row of, has 0 remaining derived, not 'not measured'", () => {
  const withKind = ciPoint("now", withUncovered(1));
  const onlyKind = pointWith("now", [["q/exceptions.tsv", EXCEPTION_TABLE]]);
  const rows = summaryRows([{ ...onlyKind, measured: null }, { ...withKind, label: "a day ago" }, { ...withKind, label: "a week ago" }]);
  const cognitive = rows.find((row) => row.kind === "cognitive");
  assert.equal(cognitive?.remaining.now, 0);
  assert.equal(cognitive?.remaining.source, "committed");
});

test("derived from committed tables: a coupling exemptions table is an exception table, and ce counts only past new-package-ce", () => {
  const baseline = "# THE COUPLING BASELINE\nlimit\tnew-package-ce\t8\nce\tp.api\t28\nce\tp.small\t8\nce\tp.tiny\t2\nmodule-edge\ta->common\t40\n";
  const exemptions = "# THE COUPLING EXEMPTIONS\nroot\tp.api.Main\texempt\tapi\tentry point: builds the whole api application, so its fan-out is the application's\t2026-11-22\n" +
    "ce-foundation\tp.common\texempt\tcommon\tshared base: the common module every service rests on, stable on purpose\n";
  const now = pointWith("now", [["q/coupling-baseline.tsv", baseline], ["q/coupling-exemptions.tsv", exemptions]]);
  const rows = summaryRows([now, now, now]);
  const kind = (name: string) => rows.find((row) => row.kind === name);
  assert.deepEqual(kind("ce")?.remaining.rows, ["q/coupling-baseline.tsv: p.api"], "8 and 2 are at or under the limit");
  assert.equal(kind("module-edge")?.remaining.now, 1, "a kind with no limit row is frozen: every row it holds remains");
  assert.deepEqual([kind("root")?.exceptions.now, kind("root")?.frozen.now, kind("root")?.remaining.now], [1, 0, 0]);
  assert.deepEqual([kind("ce-foundation")?.exceptions.now, kind("ce-foundation")?.remaining.now], [1, 0]);
});

test("a point the repository is too young for says so, it is not 'not measured'", () => {
  const young: Point = { label: "a week ago", sha: null, committedAt: null, stats: null, problem: "no origin/main commit that old", ci: null, pin: null, measured: null };
  const [row] = summaryRows([ciPoint("now", withUncovered(1)), ciPoint("a day ago", withUncovered(1)), young]);
  assert.deepEqual([row.remaining.past[1].state, row.remaining.past[1].text], ["absent", "no commit that old"]);
  assert.equal(row.frozen.past[1].text, "no commit that old");
});

test("frozen counts only baseline rows past the kind's limit; rows at or under it are listed, not counted", () => {
  const baseline = "# THE COUPLING BASELINE\nlimit\tfamily\t20\nlimit\tnew-package-ce\t8\nfamily\tp.A\t0\nfamily\tp.B\t0\nce\tp.eight\t8\nce\tp.nine\t9\nmodule-edge\ta->b\t0\n";
  const now = pointWith("now", [["q/coupling-baseline.tsv", baseline]]);
  const kind = (name: string) => summaryRows([now, now, now]).find((row) => row.kind === name);
  assert.equal(kind("family")?.frozen.now, 0, "a 0-valued family row under limit 20 is no debt");
  assert.deepEqual(kind("family")?.frozen.heldUnderLimit.length, 2);
  assert.equal(kind("ce")?.frozen.now, 1, "ce at 8 (limit 8) is held, ce at 9 is past it");
  assert.deepEqual(kind("ce")?.frozen.rows, ["q/coupling-baseline.tsv: p.nine"]);
  assert.equal(kind("module-edge")?.frozen.now, 1, "a kind with no limit row is a frozen kind: every row counts, a 0 too");
  const project = { name: "p", path: "/p", points: [now, now, now], local: null, refreshedAt: null };
  const html = renderPage({ projects: [project], staleSince: null, error: null, libraryVersion: "t" });
  assert.match(html, /held at or under the limit, not counted \(2\)/);
});

// ---- "new" (debt added since a kind was introduced) and kinds the newest results did not measure ----

const cognitiveRow = (document: ReturnType<typeof resultsDocument>) => summaryRows([ciPoint("now", document)]).filter((row) => row.kind === "cognitive")[0];

test("a kind just introduced: everything past the limit is frozen, so remaining N, frozen N, new 0", () => {
  const row = cognitiveRow(resultsDocument(3));
  assert.deepEqual([row.remaining.now, row.frozen.now, row.added.now], [4, 3, 0], "the four rows CI froze are remaining; the committed baseline holds 3 of them");
  assert.match(summaryHtml({ name: "p", path: "/p", points: [ciPoint("now", resultsDocument(3))], local: null, refreshedAt: null }), /<th>new now<\/th>/);
});

test("a past-limit row neither frozen nor excepted is new; an excepted one is not", () => {
  const row = cognitiveRow(withUncovered(1));
  assert.deepEqual([row.added.now, row.added.rows], [1, ["complexity: u0.py:u"]]);
  assert.equal(row.remaining.now, 5);
  const html = summaryHtml({ name: "p", path: "/p", points: [ciPoint("now", withUncovered(1)), ciPoint("a day ago", resultsDocument())], local: null, refreshedAt: null });
  assert.match(html, /<td class="now new bad"><a href="#rows-p-cognitive-new">1<\/a><\/td><td class="past differs"[^>]*>0 <span[^>]*>now \+1<\/span>/);
});

const OLDER = { sha: "b".repeat(40), date: "2026-12-31" };

test("a kind absent from the newest results is carried from the newest ones that measured it, and marked", () => {
  const newest = resultsDocument(3);
  delete newest.gates[0].kinds.cognitive;
  const merged = carryForward(newest, [{ ...OLDER, document: withUncovered(1) }]);
  const row = cognitiveRow(merged);
  assert.deepEqual([row.remaining.now, row.added.now, row.stale], [5, 1, "not re-measured since bbbbbbbb, 2026-12-31"]);
  assert.match(summaryHtml({ name: "p", path: "/p", points: [ciPoint("now", merged)], local: null, refreshedAt: null }), /not re-measured since bbbbbbbb, 2026-12-31/);
});

test("a kind the newest run left unmeasured takes the older value, the newest exception rows, and the mark", () => {
  const newest = resultsDocument(3);
  Object.assign(newest.gates[0].kinds.cognitive, { measured: { rows: 0, total: 0 }, past_limit: null, exceptions: [{ key: "z.py:z", added: "2027-01-01", why: "generated", limit: null }] });
  newest.gates[0].exceptions.rows = { cognitive: newest.gates[0].kinds.cognitive.exceptions };
  const alsoUnmeasured = resultsDocument(3);
  Object.assign(alsoUnmeasured.gates[0].kinds.cognitive, { measured: { rows: 0, total: 0 }, past_limit: null });
  const merged = carryForward(newest, [{ sha: "c".repeat(40), date: "2027-01-01", document: alsoUnmeasured }, { ...OLDER, document: resultsDocument(3) }]);
  const row = cognitiveRow(merged);
  assert.deepEqual([row.remaining.now, row.stale], [3, "not re-measured since bbbbbbbb, 2026-12-31"]);
});

test("a kind an older run recorded under another gate name replaces the unmeasured one, not a second gate beside it", () => {
  const newest = resultsDocument(3);
  const older = resultsDocument(3);
  older.gates[0].name = "weekly complexity";
  Object.assign(newest.gates[0].kinds.cognitive, { measured: null, past_limit: null });
  const merged = carryForward(newest, [{ ...OLDER, document: older }]);
  const row = cognitiveRow(merged);
  assert.deepEqual([merged.gates.map((gate) => gate.name), row.remaining.now, row.frozen.now], [["complexity", "coupling"], 4, 3]);
});

test("results of the same commit carry without a stale mark", () => {
  const newest = resultsDocument(3);
  delete newest.gates[0].kinds.cognitive;
  const row = cognitiveRow(carryForward(newest, [{ sha: newest.commit ?? "", date: "2027-01-01", document: resultsDocument(3) }]));
  assert.deepEqual([row.remaining.now, row.stale], [4, null]);
});

test("a kind never measured is not measured, never 0, in remaining and in new", () => {
  const newest = resultsDocument(3);
  Object.assign(newest.gates[0].kinds.cognitive, { measured: { rows: 0, total: 0 }, past_limit: null });
  const row = cognitiveRow(carryForward(newest, [{ ...OLDER, document: newest }]));
  assert.deepEqual([row.remaining.now, row.added.now, row.stale], [null, null, null]);
  assert.match(summaryHtml({ name: "p", path: "/p", points: [ciPoint("now", newest)], local: null, refreshedAt: null }), /<td class="now remaining unavailable">not measured<\/td>.*?<td class="now new unavailable">not measured<\/td>/);
});

test("gh CI lists the branch's unexpired results artifacts, a measure workflow's too, and reads one", async () => {
  const listed = (name: string, id: number, more = {}) => ({ id, name, expired: false, created_at: "2026-12-31T10:00:00Z", workflow_run: { id: 1, head_branch: "main", head_sha: SHA }, ...more });
  const artifacts = [listed(`ratchets-results-${SHA}`, 1), listed(`ratchets-results-mutation-${SHA}`, 2), listed("other", 3), listed(`ratchets-results-${SHA}`, 4, { expired: true }),
    listed(`ratchets-results-${SHA}`, 5, { workflow_run: { id: 1, head_branch: "topic", head_sha: SHA } })];
  const ci = ghCi(async (path) => (path.includes("/zip") ? zipOf({ "ratchets-results.json": JSON.stringify(resultsDocument(3)) }) : Buffer.from(JSON.stringify({ artifacts }))));
  const found = await ci.artifacts(project, "git@github.com:o/r.git", "main");
  assert.deepEqual(found.map((artifact) => [artifact.id, artifact.series, artifact.sha, artifact.created]), [[1, "ratchets-results", SHA, "2026-12-31T10:00:00Z"], [2, "ratchets-results-mutation", SHA, "2026-12-31T10:00:00Z"]]);
  assert.equal((await ci.document(project, "git@github.com:o/r.git", 2)).gates.length, 2);
});

test("the page carries a kind from an earlier results artifact", async () => {
  const repository = repositoryWith({ "ratchets.tsv": "setting\tdesign-rules\tq/rules.tsv\n", "q/baseline.tsv": FROZEN_TABLE });
  const newest = resultsDocument(3);
  delete newest.gates[0].kinds.cognitive;
  const ci: CiSource = {
    async results() { return { state: "ok", detail: "2 gates", runUrl: null, results: newest }; },
    async artifacts() { return [{ id: 2, series: "ratchets-results", sha: OLDER.sha, created: "2020-01-01T00:00:00Z" }]; },
    async document() { return resultsDocument(3); },
  };
  const monitor = monitorOver(`alpha\tpath\t${repository}\n`, 0, memoryState(), ci);
  await monitor.refresh();
  const [now] = monitor.snapshot().projects[0].points;
  assert.equal(summaryRows([now]).filter((row) => row.kind === "cognitive")[0].stale, "not re-measured since bbbbbbbb, 2020-01-01");
});

test("a weekly measure's artifact is found behind any number of newer gate runs: the search is per series of names", async () => {
  const gateRuns = Array.from({ length: 40 }, (_, index) => ({ id: 100 + index, series: "ratchets-results", sha: SHA, created: "2020-01-02T00:00:00Z" }));
  const picked = newestPerSeries([...gateRuns, { id: 7, series: "ratchets-results-coverage", sha: OLDER.sha, created: "2020-01-01T00:00:00Z" }], 30);
  assert.deepEqual([picked.length, picked.at(-1)?.id], [31, 7]);
});
