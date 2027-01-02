// Refreshes every project's points (now, a day ago, a week ago, and the local main when it differs) and holds the latest result.
import { cacheKey } from "./cache.ts";
import type { Cache } from "./cache.ts";
import { isCiResults, isCiState, newestPerSeries } from "./ci.ts";
import type { ResultsArtifact } from "./ci.ts";
import { carryForward } from "./carry.ts";
import type { OlderResults } from "./carry.ts";
import { isResultsDocument } from "./results.ts";
import type { ResultsDocument } from "./results.ts";
import type { CiResults, CiSource } from "./ci.ts";
import type { Project, WebConfig } from "./config.ts";
import { dictionaryOf, isNumber, isString, listOf, nullable, optional, shape } from "./decode.ts";
import type { Guard } from "./decode.ts";
import { exitedWith } from "./git.ts";
import type { Git } from "./git.ts";
import { keyFiles } from "./keyFiles.ts";
import type { KeyFiles } from "./keyFiles.ts";
import { isPinView, viewPin } from "./library.ts";
import { messageOf, warn } from "./log.ts";
import type { Library, PinView } from "./library.ts";
import { isCommitStats, measureCommit } from "./measure.ts";
import type { CommitStats } from "./measure.ts";
import { isMeasuredRow, measuredRows, tablesOf } from "./results.ts";
import type { MeasuredRow } from "./results.ts";

export interface Point {
  label: string;
  sha: string | null;
  committedAt: string | null;
  stats: CommitStats | null;
  problem: string | null;
  /** what the CI source said for this commit; null for a point that reads no CI (the local main) */
  ci: Pick<CiResults, "state" | "detail" | "runUrl"> | null;
  /** the library version the project pins at this commit */
  pin: PinView | null;
  /** what CI measured per gate and kind, and the library version that measured it; null when CI said nothing usable */
  measured: { library: string; rows: MeasuredRow[] } | null;
  /** what the keys of this point's rows name where it is no file with an extension (scripts, directories); absent in a state saved before */
  keyFiles?: KeyFiles;
}

export interface ProjectState {
  name: string;
  path: string;
  points: Point[];
  /** the local main branch, when it is at another commit than the remote's */
  local: Point | null;
  refreshedAt: string | null;
}

const isPoint = shape<Point>({
  label: isString,
  sha: nullable(isString),
  committedAt: nullable(isString),
  stats: nullable(isCommitStats),
  problem: nullable(isString),
  ci: nullable(shape<NonNullable<Point["ci"]>>({ state: isCiState, detail: isString, runUrl: nullable(isString) })),
  pin: nullable(isPinView),
  measured: nullable(shape<NonNullable<Point["measured"]>>({ library: isString, rows: listOf(isMeasuredRow) })),
  keyFiles: optional(dictionaryOf(dictionaryOf(isNumber))),
});
export const isProjectState: Guard<ProjectState> = shape<ProjectState>({
  name: isString,
  path: isString,
  points: listOf(isPoint),
  local: nullable(isPoint),
  refreshedAt: nullable(isString),
});

/** The last measured state, kept on disk so a restart shows the previous numbers at once. */
export interface StateStore {
  load(): Promise<ProjectState[]>;
  save(projects: ProjectState[]): Promise<void>;
}

export interface MonitorDeps {
  git: Git;
  cache: Cache;
  state: StateStore;
  ci: CiSource;
  library: Library;
  readConfig: () => Promise<WebConfig>;
  fiveMinuteLoad: () => number;
  now: () => number;
  version: string;
}

const HOUR_MS = 3_600_000;
const POINTS: Array<{ label: string; ageMs: number }> = [
  { label: "now", ageMs: 0 },
  { label: "a day ago", ageMs: 24 * HOUR_MS },
  { label: "a week ago", ageMs: 7 * 24 * HOUR_MS },
];
const LOCAL_LABEL = "local main";
/** Earlier results of each series searched for a kind the commit's results did not measure. */
const ARTIFACTS_BACK = 30;
const DOWNLOADS_AT_ONCE = 5;

function problemPoint(label: string, problem: string): Point {
  return { label, sha: null, committedAt: null, stats: null, problem, ci: null, pin: null, measured: null };
}

/** The tables CI's gates read replace the committed ones of the same path; the rest stay as committed. */
export function withCiTables(stats: CommitStats, ci: CiResults): CommitStats {
  if (ci.results === null) return stats;
  const fromCi = tablesOf(ci.results, { kind: "ci", link: ci.runUrl }, stats.tableLanguages ?? {});
  const replaced = new Set(fromCi.map((table) => table.path));
  return { ...stats, tables: [...stats.tables.filter((table) => !replaced.has(table.path)), ...fromCi] };
}

/** A commit whose tables were not read here: CI's alone, with the registry's languages and file counts the last round knew. */
function bareStats(sha: string, previous: Point | null): CommitStats {
  const known = previous?.stats ?? null;
  return { sha, onLibrary: true, pin: { kind: "none", ref: null }, tables: [], tableLanguages: known?.tableLanguages ?? {}, trackedFiles: known?.trackedFiles ?? {} };
}

async function branchOf(git: Git, project: Project): Promise<string> {
  if (project.branch !== null) return project.branch;
  try {
    return (await git.run(project.path, ["symbolic-ref", "--short", "refs/remotes/origin/HEAD"])).trim().replace(/^origin\//, "");
  } catch (error) {
    // exit 1: the remote names no default branch
    if (!exitedWith(error, 1)) warn(`${project.name}: the remote's default branch was not read, using main`, error);
    return "main";
  }
}

async function remoteUrlOf(git: Git, project: Project): Promise<string | null> {
  try {
    return (await git.run(project.path, ["remote", "get-url", "origin"])).trim();
  } catch (error) {
    // exit 2: the repository has no such remote
    if (!exitedWith(error, 2)) warn(`${project.name}: the origin url was not read`, error);
    return null;
  }
}

/** What one refresh reads once and every project of it shares. */
interface Round {
  deps: MonitorDeps;
  releases: string[];
  /** the machine is busy: nothing is measured locally (a commit not measured before is read from CI alone) */
  busy: boolean;
}

/** A project's repository as this round found it. */
interface Repository {
  project: Project;
  branch: string;
  remoteUrl: string | null;
}

class ProjectRound {
  private readonly round: Round;
  private readonly repository: Repository;
  private readonly previous: ProjectState | null;
  /** the branch's results artifacts, listed once a round */
  private listed: Promise<ResultsArtifact[]> | null = null;

  constructor(round: Round, repository: Repository, previous: ProjectState | null) {
    this.round = round;
    this.repository = repository;
    this.previous = previous;
  }

  /** The commit's committed tables; null while the machine is busy and the commit was never measured. */
  private async committed(sha: string): Promise<CommitStats | null> {
    const { deps, busy } = this.round;
    const { project } = this.repository;
    const measure = async (): Promise<CommitStats | null> => (busy ? null : measureCommit(deps.git, project.path, sha));
    return this.cachedOr(cacheKey(project.name, sha, deps.version), isCommitStats, measure, (stats) => stats !== null);
  }

  private async ciResults(sha: string): Promise<CiResults> {
    const { deps } = this.round;
    const { project, remoteUrl } = this.repository;
    const measure = (): Promise<CiResults> => deps.ci.results(project, remoteUrl, sha);
    return this.cachedOr(cacheKey(project.name, sha, "ci", deps.version), isCiResults, measure, (results) => results.state === "ok");
  }

  /** What the cache holds under `key` when `guard` takes it, else `measure()`'s answer, which is cached when `keep` takes it. */
  private async cachedOr<T>(key: string, guard: Guard<NonNullable<T>>, measure: () => Promise<T>, keep: (value: T) => boolean): Promise<T> {
    const { cache } = this.round.deps;
    const cached = await cache.get(key);
    const failed: string[] = [];
    if (guard(cached, failed)) return cached;
    if (cached !== null) warn(`cache entry ${key} is not as this page writes it, measuring again`, `field ${failed.join(".")}`);
    const value = await measure();
    if (keep(value)) await cache.put(key, value);
    return value;
  }

  private artifacts(): Promise<ResultsArtifact[]> {
    const { ci } = this.round.deps;
    const { project, remoteUrl, branch } = this.repository;
    this.listed ??= ci.artifacts(project, remoteUrl, branch).catch((error: unknown) => {
      warn(`${project.name}: earlier results were not listed, unmeasured kinds stay unmeasured`, error);
      return [];
    });
    return this.listed;
  }

  private async olderDocument(artifact: ResultsArtifact): Promise<OlderResults[]> {
    const { cache, ci, version } = this.round.deps;
    const { project, remoteUrl } = this.repository;
    const key = cacheKey(project.name, String(artifact.id), "artifact", version);
    const read = async (): Promise<ResultsDocument> => ci.document(project, remoteUrl, artifact.id);
    try {
      const cached = await cache.get(key);
      const document = isResultsDocument(cached, []) ? cached : await read();
      if (document !== cached) await cache.put(key, document);
      return [{ sha: artifact.sha, date: artifact.created.slice(0, 10), document }];
    } catch (error) {
      warn(`${project.name}: the results of artifact ${artifact.id} were not read`, error);
      return [];
    }
  }

  /** `results` with what they did not measure carried from the artifacts uploaded before the point's time. */
  private async carriedResults(answer: CiResults, ageMs: number): Promise<CiResults> {
    if (answer.results === null) return answer;
    const before = this.round.deps.now() - ageMs;
    const earlier = newestPerSeries((await this.artifacts()).filter((artifact) => Date.parse(artifact.created) <= before), ARTIFACTS_BACK);
    return { ...answer, results: carryForward(answer.results, await this.olderDocuments(earlier)) };
  }

  /** The artifacts' documents in their order, a few downloads at a time. */
  private async olderDocuments(artifacts: ResultsArtifact[]): Promise<OlderResults[]> {
    if (artifacts.length === 0) return [];
    const batch = await Promise.all(artifacts.slice(0, DOWNLOADS_AT_ONCE).map((artifact) => this.olderDocument(artifact)));
    return [...batch.flat(), ...(await this.olderDocuments(artifacts.slice(DOWNLOADS_AT_ONCE)))];
  }

  private async commitDate(sha: string): Promise<string> {
    return (await this.round.deps.git.run(this.repository.project.path, ["log", "-1", "--format=%cI", sha])).trim();
  }

  private async resolve(ageMs: number): Promise<string> {
    const { git, now } = this.round.deps;
    const { project, branch } = this.repository;
    if (ageMs === 0) return (await git.run(project.path, ["rev-parse", "--verify", `origin/${branch}`])).trim();
    const seconds = Math.floor((now() - ageMs) / 1000);
    return (await git.run(project.path, ["rev-list", "-1", `--before=${seconds}`, `origin/${branch}`])).trim();
  }

  async point(label: string, ageMs: number, previous: Point | null): Promise<Point> {
    try {
      const sha = await this.resolve(ageMs);
      if (sha === "") return problemPoint(label, `no origin/${this.repository.branch} commit that old`);
      const committedAt = await this.commitDate(sha);
      const committed = await this.committed(sha);
      const ci = await this.carriedResults(await this.ciResults(sha), ageMs);
      if (committed === null) return this.fromCiOnly(label, sha, committedAt, ci, previous);
      return this.built(label, sha, committedAt, committed, ci, await viewPin(this.round.deps.library, committed.pin, this.round.releases));
    } catch (error) {
      return problemPoint(label, `could not measure: ${messageOf(error)}`);
    }
  }

  /** The point of a commit: its committed tables with CI's over them, what CI measured, and what its keys name. */
  private async built(label: string, sha: string, committedAt: string, committed: CommitStats, ci: CiResults, pin: PinView | null): Promise<Point> {
    const stats = withCiTables(committed, ci);
    const measured = ci.results === null ? null : { library: ci.results.library, rows: measuredRows(ci.results, committed.tableLanguages ?? {}) };
    return { label, sha, committedAt, stats, problem: null, ci: { state: ci.state, detail: ci.detail, runUrl: ci.runUrl }, pin, measured, keyFiles: await this.keyFilesOf(sha, stats, measured) };
  }

  /** A busy round, a commit never measured locally: CI's results alone when it has them, else what the last round showed for it. */
  private async fromCiOnly(label: string, sha: string, committedAt: string, ci: CiResults, previous: Point | null): Promise<Point> {
    if (ci.results === null) return previous ?? problemPoint(label, "the machine is busy: not measured yet, and CI has no results for it");
    return this.built(label, sha, committedAt, bareStats(sha, previous), ci, previous?.sha === sha ? previous.pin : null);
  }

  /** What the keys of the point's rows name that carries no extension, read from the commit: empty when the repository cannot be read now. */
  private async keyFilesOf(sha: string, stats: CommitStats, measured: Point["measured"]): Promise<KeyFiles> {
    const keys = [...stats.tables.flatMap((table) => Object.values(table.kinds).flatMap((kind) => kind.entries.map(([key]) => key))), ...(measured?.rows ?? []).flatMap((row) => row.remaining ?? [])];
    const { project } = this.repository;
    return keyFiles(this.round.deps.git, project.path, sha, keys).catch((error: unknown) => {
      warn(`${project.name}: the files the keys name at ${sha} were not read`, error);
      return {};
    });
  }

  /** A local main that is an ancestor of the remote's holds nothing the remote lacks: it is only stale. */
  private async isBehind(sha: string, remoteSha: string | null): Promise<boolean> {
    if (remoteSha === null) return false;
    try {
      await this.round.deps.git.run(this.repository.project.path, ["merge-base", "--is-ancestor", sha, remoteSha]);
      return true;
    } catch (error) {
      // exit 1: no ancestor
      if (!exitedWith(error, 1)) warn(`${this.repository.project.name}: whether ${sha} is behind the remote was not read`, error);
      return false;
    }
  }

  /** The local branch, measured from what it commits, when it is not at the remote's commit. */
  async local(remoteSha: string | null): Promise<Point | null> {
    const { deps, busy, releases } = this.round;
    const { project, branch } = this.repository;
    if (busy) return this.previous?.local ?? null;
    try {
      const sha = (await deps.git.run(project.path, ["rev-parse", "--verify", "--quiet", `refs/heads/${branch}`])).trim();
      if (sha === "" || sha === remoteSha || (await this.isBehind(sha, remoteSha))) return null;
      const committedAt = await this.commitDate(sha);
      const stats = await this.committed(sha);
      if (stats === null) return null;
      return { label: LOCAL_LABEL, sha, committedAt, stats, problem: null, ci: null, pin: await viewPin(deps.library, stats.pin, releases), measured: null };
    } catch (error) {
      // exit 1: there is no local branch of that name
      if (!exitedWith(error, 1)) warn(`${project.name}: local ${branch} was not measured`, error);
      return null;
    }
  }
}

async function fetchWarning(deps: MonitorDeps, project: Project): Promise<string | null> {
  try {
    await deps.git.run(project.path, ["fetch", "--quiet", "origin"]);
    return null;
  } catch (error) {
    return messageOf(error);
  }
}

async function refreshProject(shared: Round, project: Project, previous: ProjectState | null): Promise<ProjectState> {
  const { deps, busy } = shared;
  const fetchFailure = busy ? null : await fetchWarning(deps, project);
  const repository = { project, branch: await branchOf(deps.git, project), remoteUrl: await remoteUrlOf(deps.git, project) };
  const round = new ProjectRound(shared, repository, previous);
  const points: Point[] = [];
  for (const [index, { label, ageMs }] of POINTS.entries()) points.push(await round.point(label, ageMs, previous?.points[index] ?? null));
  if (fetchFailure !== null && points[0].problem === null) points[0].problem = `git fetch failed, showing the last fetched state: ${fetchFailure}`;
  const local = await round.local(points[0].sha);
  return { name: project.name, path: project.path, points, local, refreshedAt: new Date(deps.now()).toISOString() };
}

export class Monitor {
  private readonly deps: MonitorDeps;
  private projects: ProjectState[] = [];
  private staleSinceMs: number | null = null;
  private lastError: string | null = null;
  private running = false;
  private restoredFrom: string | null = null;
  private partial = false;

  constructor(deps: MonitorDeps) {
    this.deps = deps;
  }

  snapshot(): { projects: ProjectState[]; staleSince: string | null; error: string | null; restoredFrom: string | null } {
    const staleSince = this.staleSinceMs === null ? null : new Date(this.staleSinceMs).toISOString();
    return { projects: this.projects, staleSince, error: this.lastError, restoredFrom: this.restoredFrom };
  }

  /** True while the last round measured nothing locally (the machine was busy): the caller should try again soon. */
  needsRetry(): boolean {
    return this.partial;
  }

  /** The last saved state, shown at once with the time it was measured; an unreadable file is no state. */
  async restore(): Promise<void> {
    const saved = await this.deps.state.load().catch((error: unknown) => {
      warn("the saved state was not loaded", error);
      return [];
    });
    if (saved.length === 0 || this.projects.length > 0) return;
    this.projects = saved;
    this.restoredFrom = saved.map((project) => project.refreshedAt ?? "").sort()[0] || null;
  }

  private async persist(): Promise<void> {
    try {
      await this.deps.state.save(this.projects);
    } catch (error) {
      this.lastError = `could not save the measured state: ${messageOf(error)}`;
    }
  }

  /** One round. While the machine is busy only CI's results are read (HTTP); nothing is measured locally. */
  async refresh(): Promise<void> {
    if (this.running) return;
    this.running = true;
    try {
      const config = await this.deps.readConfig();
      const busy = this.deps.fiveMinuteLoad() >= config.settings.loadLimit;
      if (busy) this.staleSinceMs ??= this.deps.now();
      const releases = await this.deps.library.releases().catch((error: unknown) => {
        warn("the library's releases were not listed", error);
        return [];
      });
      const round = { deps: this.deps, releases, busy };
      const before = this.projects;
      const next: ProjectState[] = [];
      for (const project of config.projects) {
        const previous = before.find((state) => state.name === project.name) ?? null;
        next.push(await refreshProject(round, project, previous));
        this.projects = [...next, ...before.filter((state) => !next.some((done) => done.name === state.name) && config.projects.some((p) => p.name === state.name))];
        this.restoredFrom = null;
        await this.persist();
      }
      this.projects = next;
      this.partial = busy;
      if (!busy) {
        this.lastError = null;
        this.staleSinceMs = null;
      }
    } catch (error) {
      this.lastError = messageOf(error);
      this.staleSinceMs ??= this.deps.now();
    } finally {
      this.running = false;
    }
  }
}
