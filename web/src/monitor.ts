// Refreshes every project's points (now, a day ago, a week ago, and the local main when it differs) and holds the latest result.
import { cacheKey } from "./cache.ts";
import type { Cache } from "./cache.ts";
import type { CiResults, CiSource } from "./ci.ts";
import type { Project, WebConfig } from "./config.ts";
import type { Git } from "./git.ts";
import { keyFiles } from "./keyFiles.ts";
import type { KeyFiles } from "./keyFiles.ts";
import { viewPin } from "./library.ts";
import type { Library, PinView } from "./library.ts";
import { measureCommit } from "./measure.ts";
import type { CommitStats } from "./measure.ts";
import { measuredRows, tablesOf } from "./results.ts";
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

function messageOf(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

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
  } catch {
    return "main";
  }
}

async function remoteUrlOf(git: Git, project: Project): Promise<string | null> {
  try {
    return (await git.run(project.path, ["remote", "get-url", "origin"])).trim();
  } catch {
    return null;
  }
}

class ProjectRound {
  private readonly deps: MonitorDeps;
  private readonly project: Project;
  private readonly branch: string;
  private readonly remoteUrl: string | null;
  private readonly releases: string[];
  /** the machine is busy: nothing is measured locally (a commit not measured before is read from CI alone) */
  private readonly busy: boolean;
  private readonly previous: ProjectState | null;

  constructor(deps: MonitorDeps, project: Project, branch: string, remoteUrl: string | null, releases: string[], busy: boolean, previous: ProjectState | null) {
    this.releases = releases;
    this.busy = busy;
    this.previous = previous;
    this.deps = deps;
    this.project = project;
    this.branch = branch;
    this.remoteUrl = remoteUrl;
  }

  /** The commit's committed tables; null while the machine is busy and the commit was never measured. */
  private async committed(sha: string): Promise<CommitStats | null> {
    const measure = async (): Promise<CommitStats | null> => (this.busy ? null : measureCommit(this.deps.git, this.project.path, sha));
    return this.cachedOr(cacheKey(this.project.name, sha, this.deps.version), measure, (stats) => stats !== null);
  }

  private async ciResults(sha: string): Promise<CiResults> {
    const measure = (): Promise<CiResults> => this.deps.ci.results(this.project, this.remoteUrl, sha);
    return this.cachedOr(cacheKey(this.project.name, sha, "ci", this.deps.version), measure, (results) => results.state === "ok");
  }

  /** What the cache holds under `key`, else `measure()`'s answer, which is cached when `keep` takes it. */
  private async cachedOr<T>(key: string, measure: () => Promise<T>, keep: (value: T) => boolean): Promise<T> {
    const cached = (await this.deps.cache.get(key)) as T | null;
    if (cached !== null) return cached;
    const value = await measure();
    if (keep(value)) await this.deps.cache.put(key, value);
    return value;
  }

  private async commitDate(sha: string): Promise<string> {
    return (await this.deps.git.run(this.project.path, ["log", "-1", "--format=%cI", sha])).trim();
  }

  private async resolve(ageMs: number): Promise<string> {
    const { git } = this.deps;
    if (ageMs === 0) return (await git.run(this.project.path, ["rev-parse", "--verify", `origin/${this.branch}`])).trim();
    const seconds = Math.floor((this.deps.now() - ageMs) / 1000);
    return (await git.run(this.project.path, ["rev-list", "-1", `--before=${seconds}`, `origin/${this.branch}`])).trim();
  }

  async point(label: string, ageMs: number, previous: Point | null): Promise<Point> {
    try {
      const sha = await this.resolve(ageMs);
      if (sha === "") return problemPoint(label, `no origin/${this.branch} commit that old`);
      const committedAt = await this.commitDate(sha);
      const committed = await this.committed(sha);
      const ci = await this.ciResults(sha);
      if (committed === null) return this.fromCiOnly(label, sha, committedAt, ci, previous);
      return this.built(label, sha, committedAt, committed, ci, await viewPin(this.deps.library, committed.pin, this.releases));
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
    return keyFiles(this.deps.git, this.project.path, sha, keys).catch(() => ({}));
  }

  /** A local main that is an ancestor of the remote's holds nothing the remote lacks: it is only stale. */
  private async isBehind(sha: string, remoteSha: string | null): Promise<boolean> {
    if (remoteSha === null) return false;
    try {
      await this.deps.git.run(this.project.path, ["merge-base", "--is-ancestor", sha, remoteSha]);
      return true;
    } catch {
      return false;
    }
  }

  /** The local branch, measured from what it commits, when it is not at the remote's commit. */
  async local(remoteSha: string | null): Promise<Point | null> {
    if (this.busy) return this.previous?.local ?? null;
    try {
      const sha = (await this.deps.git.run(this.project.path, ["rev-parse", "--verify", "--quiet", `refs/heads/${this.branch}`])).trim();
      if (sha === "" || sha === remoteSha || (await this.isBehind(sha, remoteSha))) return null;
      const committedAt = await this.commitDate(sha);
      const stats = await this.committed(sha);
      if (stats === null) return null;
      return { label: LOCAL_LABEL, sha, committedAt, stats, problem: null, ci: null, pin: await viewPin(this.deps.library, stats.pin, this.releases), measured: null };
    } catch {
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

async function refreshProject(deps: MonitorDeps, project: Project, releases: string[], busy: boolean, previous: ProjectState | null): Promise<ProjectState> {
  const fetchFailure = busy ? null : await fetchWarning(deps, project);
  const round = new ProjectRound(deps, project, await branchOf(deps.git, project), await remoteUrlOf(deps.git, project), releases, busy, previous);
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
    const saved = await this.deps.state.load().catch(() => []);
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
      const releases = await this.deps.library.releases().catch(() => []);
      const before = this.projects;
      const next: ProjectState[] = [];
      for (const project of config.projects) {
        const previous = before.find((state) => state.name === project.name) ?? null;
        next.push(await refreshProject(this.deps, project, releases, busy, previous));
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
