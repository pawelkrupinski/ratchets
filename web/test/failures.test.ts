// What the page handles it also says: a source it lost is named with its cause, a normal "no such thing" is not, and a document
// is typed only once its fields were looked at.
import assert from "node:assert/strict";
import { execFileSync, spawnSync } from "node:child_process";
import { mkdirSync, mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import type { TestContext } from "node:test";
import { cacheKey, fileCache } from "../src/cache.ts";
import { ghCi } from "../src/ci.ts";
import { parseWebConfig } from "../src/config.ts";
import { nodeGit } from "../src/git.ts";
import type { Git } from "../src/git.ts";
import { gitLibrary } from "../src/library.ts";
import { Monitor } from "../src/monitor.ts";
import type { MonitorDeps } from "../src/monitor.ts";
import { parseResults } from "../src/results.ts";
import { fileState } from "../src/state.ts";
import { FROZEN_TABLE, repositoryWith, resultsDocument } from "./fixtures.ts";

function warnings(context: TestContext): string[] {
  const said: string[] = [];
  context.mock.method(console, "warn", (text: string) => void said.push(text));
  return said;
}

const directory = (): string => mkdtempSync(join(tmpdir(), "ratchets-failures-"));

test("a cache entry that is not JSON is measured again and said; one never written is quiet", async (context) => {
  const said = warnings(context);
  const root = directory();
  writeFileSync(join(root, "bad.json"), "{not json");
  assert.equal(await fileCache(root).get("none"), null);
  assert.deepEqual(said, []);
  assert.equal(await fileCache(root).get("bad"), null);
  assert.equal(said.length, 1);
  assert.match(said[0], /bad\.json is unreadable.*JSON/);
});

test("a saved state that is broken or misshapen is no state, and said; another version's and none are quiet", async (context) => {
  const said = warnings(context);
  const path = join(directory(), "state.json");
  assert.deepEqual(await fileState(path).load(), []);
  writeFileSync(path, JSON.stringify({ version: 99, projects: [] }));
  assert.deepEqual(await fileState(path).load(), []);
  assert.deepEqual(said, []);
  writeFileSync(path, "{not json");
  assert.deepEqual(await fileState(path).load(), []);
  writeFileSync(path, JSON.stringify({ version: 1, projects: [{ name: "p", path: "/p", points: [{ label: 3 }], local: null, refreshedAt: null }] }));
  assert.deepEqual(await fileState(path).load(), []);
  assert.equal(said.length, 2);
  assert.match(said[1], /projects\.0\.points\.0\.label/);
});

test("a results document with a field of another type is refused, the field named", () => {
  const document = resultsDocument();
  const broken = JSON.parse(JSON.stringify(document));
  broken.gates[0].kinds.cognitive.frozen = "none";
  assert.throws(() => parseResults(JSON.stringify(broken)), /gates\.0\.kinds\.cognitive\.frozen/);
});

test("gh answering another shape is unavailable, the missing field named", async () => {
  const ci = ghCi(async (path) => Buffer.from(path.includes("/runs?") ? "{}" : JSON.stringify({ artifacts: [] })));
  const project = parseWebConfig("p\tpath\t/p\n", "/h").projects[0];
  const answer = await ci.results(project, "git@github.com:o/r.git", "a".repeat(40));
  assert.equal(answer.state, "unavailable");
  assert.match(answer.detail, /workflow_runs/);
});

const failing = (command: string): Git => ({
  run: (repo, args) => (args[0] === command ? Promise.reject(new Error(`git ${command}: broken`)) : nodeGit.run(repo, args)),
  catFiles: nodeGit.catFiles,
});

test("the library's tags not fetched or not read are said", async (context) => {
  const said = warnings(context);
  const repository = repositoryWith({ "README.md": "x\n" });
  assert.deepEqual(await gitLibrary(failing("fetch"), repository).releases(), []);
  assert.equal(await gitLibrary(failing("tag"), repository).tagAt("c".repeat(40)), null);
  assert.equal(said.length, 2);
  assert.match(said[0], /not fetched.*broken/);
  assert.match(said[1], /release tag of c{40}.*broken/);
});

function monitorOf(repository: string, deps: Partial<MonitorDeps>): Monitor {
  return new Monitor({
    git: nodeGit,
    cache: { get: async () => null, put: async () => {} },
    state: { load: async () => [], save: async () => {} },
    ci: { results: async () => ({ state: "no-artifact", detail: "none", runUrl: null, results: null }), artifacts: async () => [], document: async () => { throw new Error("no artifact"); } },
    library: { releases: async () => [], tagAt: async () => null },
    readConfig: async () => parseWebConfig(`p\tpath\t${repository}\n`, "/h"),
    fiveMinuteLoad: () => 0,
    now: Date.now,
    version: "test",
    ...deps,
  });
}

/** A clone whose local main is one commit of its own past the remote's, with no default branch named and (on request) no origin. */
function divergedClone(): string {
  const repository = repositoryWith({ "ratchets.tsv": "setting\tdesign-rules\tq/rules.tsv\n", "q/baseline.tsv": FROZEN_TABLE });
  execFileSync("git", ["-c", "user.name=t", "-c", "user.email=t@e.test", "-c", "commit.gpgsign=false", "commit", "-q", "--allow-empty", "-m", "local"], { cwd: repository });
  return repository;
}

test("a repository with no default branch named, no origin url or no local branch says nothing: those are answers", async (context) => {
  const said = warnings(context);
  const repository = divergedClone();
  await monitorOf(repository, {}).refresh();
  execFileSync("git", ["checkout", "-q", "--detach"], { cwd: repository });
  execFileSync("git", ["branch", "-q", "-D", "main"], { cwd: repository });
  const noUrl: Git = { run: (repo, args) => nodeGit.run(repo, args[0] === "remote" ? ["remote", "get-url", "absent"] : args), catFiles: nodeGit.catFiles };
  await monitorOf(repository, { git: noUrl }).refresh();
  assert.deepEqual(said, []);
});

for (const [command, expected] of [["symbolic-ref", /default branch was not read/], ["remote", /origin url was not read/], ["merge-base", /behind the remote was not read/]] as const) {
  test(`a git ${command} that fails is said with its cause`, async (context) => {
    const said = warnings(context);
    await monitorOf(divergedClone(), { git: failing(command) }).refresh();
    assert.ok(said.some((line) => expected.test(line) && line.includes("broken")), said.join("\n"));
  });
}

test("a local branch or the keys' files that cannot be read are said", async (context) => {
  const said = warnings(context);
  const local: Git = { run: (repo, args) => (args.includes("refs/heads/main") ? Promise.reject(new Error("broken")) : nodeGit.run(repo, args)), catFiles: nodeGit.catFiles };
  await monitorOf(divergedClone(), { git: local }).refresh();
  assert.match(said.join("\n"), /local main was not measured: broken/);
  const scriptRow = repositoryWith({ "ratchets.tsv": "setting\tx\ty\n", "q/baseline.tsv": "# THE X BASELINE\ncognitive\tbin/tool:f\t20\n", "bin/tool": "#!/bin/sh\n" });
  const unlisted: Git = { run: (repo, args) => nodeGit.run(repo, args), catFiles: (repo, specs) => (specs.some((spec) => spec.endsWith(":bin/tool")) ? Promise.reject(new Error("broken")) : nodeGit.catFiles(repo, specs)) };
  said.length = 0;
  await monitorOf(scriptRow, { git: unlisted }).refresh();
  assert.match(said.join("\n"), /files the keys name at [0-9a-f]{40} were not read: broken/);
});

test("releases and a saved state that fail are said", async (context) => {
  const said = warnings(context);
  const broken = async (): Promise<never> => { throw new Error("broken"); };
  const monitor = monitorOf(divergedClone(), { library: { releases: broken, tagAt: async () => null }, state: { load: broken, save: async () => {} } });
  await monitor.restore();
  await monitor.refresh();
  assert.match(said.join("\n"), /saved state was not loaded: broken/);
  assert.match(said.join("\n"), /releases were not listed: broken/);
});

test("a cache entry of another shape is measured again, not shown", async (context) => {
  const said = warnings(context);
  const repository = repositoryWith({ "README.md": "x\n" });
  const sha = (await nodeGit.run(repository, ["rev-parse", "HEAD"])).trim();
  const committed = cacheKey("p", sha, "test");
  const monitor = monitorOf(repository, { cache: { get: async (key) => (key === committed ? { sha } : null), put: async () => {} } });
  await monitor.refresh();
  assert.equal(monitor.snapshot().projects[0].points[0].problem, null);
  assert.match(said.join("\n"), /is not as this page writes it.*onLibrary/);
});

test("a config that is there and cannot be read stops the start with the cause, not 'no config'", () => {
  const home = directory();
  mkdirSync(join(home, "web.tsv"));
  const server = new URL("../src/server.ts", import.meta.url).pathname;
  const run = spawnSync(process.execPath, [server, "--config", join(home, "web.tsv")], { env: { PATH: process.env.PATH, HOME: home }, encoding: "utf8", timeout: 30_000 });
  assert.equal(run.status, 1);
  assert.match(run.stderr, /EISDIR/);
});
