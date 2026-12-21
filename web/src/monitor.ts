// Refreshes every project's points (now, a day ago, a week ago, and the local main when it differs) and holds the latest result.
import { cacheKey } from "./cache.ts";
import type { Cache } from "./cache.ts";
import type { CiResults, CiSource } from "./ci.ts";
import type { Project, WebConfig } from "./config.ts";
import type { Git } from "./git.ts";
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
}

export interface ProjectState {
  name: string;
  path: string;
  points: Point[];
  /** the local main branch, when it is at another commit than the remote's */
  local: Point | null;
  refreshedAt: string | null;
}

export interface MonitorDeps {
  git: Git;
  cache: Cache;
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
  const fromCi = tablesOf(ci.results, { kind: "ci", link: ci.runUrl });
  const replaced = new Set(fromCi.map((table) => table.path));
  return { ...stats, tables: [...stats.tables.filter((table) => !replaced.has(table.path)), ...fromCi] };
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

  constructor(deps: MonitorDeps, project: Project, branch: string, remoteUrl: string | null, releases: string[]) {
    this.releases = releases;
    this.deps = deps;
    this.project = project;
    this.branch = branch;
    this.remoteUrl = remoteUrl;
  }

  private async committed(sha: string): Promise<CommitStats> {
    const key = cacheKey(this.project.name, sha, this.deps.version);
    const cached = (await this.deps.cache.get(key)) as CommitStats | null;
    if (cached !== null) return cached;
    const stats = await measureCommit(this.deps.git, this.project.path, sha);
    await this.deps.cache.put(key, stats);
    return stats;
  }

  private async ciResults(sha: string): Promise<CiResults> {
    const key = cacheKey(this.project.name, sha, "ci", this.deps.version);
    const cached = (await this.deps.cache.get(key)) as CiResults | null;
    if (cached !== null) return cached;
    const results = await this.deps.ci.results(this.project, this.remoteUrl, sha);
    if (results.state === "ok") await this.deps.cache.put(key, results);
    return results;
  }

  private async resolve(ageMs: number): Promise<string> {
    const { git } = this.deps;
    if (ageMs === 0) return (await git.run(this.project.path, ["rev-parse", "--verify", `origin/${this.branch}`])).trim();
    const seconds = Math.floor((this.deps.now() - ageMs) / 1000);
    return (await git.run(this.project.path, ["rev-list", "-1", `--before=${seconds}`, `origin/${this.branch}`])).trim();
  }

  async point(label: string, ageMs: number): Promise<Point> {
    try {
      const sha = await this.resolve(ageMs);
      if (sha === "") return problemPoint(label, `no origin/${this.branch} commit that old`);
      const committedAt = (await this.deps.git.run(this.project.path, ["log", "-1", "--format=%cI", sha])).trim();
      const committed = await this.committed(sha);
      const ci = await this.ciResults(sha);
      const stats = withCiTables(committed, ci);
      const pin = await viewPin(this.deps.library, committed.pin, this.releases);
      const measured = ci.results === null ? null : { library: ci.results.library, rows: measuredRows(ci.results) };
      return { label, sha, committedAt, stats, problem: null, ci: { state: ci.state, detail: ci.detail, runUrl: ci.runUrl }, pin, measured };
    } catch (error) {
      return problemPoint(label, `could not measure: ${messageOf(error)}`);
    }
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
    try {
      const sha = (await this.deps.git.run(this.project.path, ["rev-parse", "--verify", "--quiet", `refs/heads/${this.branch}`])).trim();
      if (sha === "" || sha === remoteSha || (await this.isBehind(sha, remoteSha))) return null;
      const committedAt = (await this.deps.git.run(this.project.path, ["log", "-1", "--format=%cI", sha])).trim();
      const stats = await this.committed(sha);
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

async function refreshProject(deps: MonitorDeps, project: Project, releases: string[]): Promise<ProjectState> {
  const fetchFailure = await fetchWarning(deps, project);
  const round = new ProjectRound(deps, project, await branchOf(deps.git, project), await remoteUrlOf(deps.git, project), releases);
  const points: Point[] = [];
  for (const { label, ageMs } of POINTS) points.push(await round.point(label, ageMs));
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

  constructor(deps: MonitorDeps) {
    this.deps = deps;
  }

  snapshot(): { projects: ProjectState[]; staleSince: string | null; error: string | null } {
    const staleSince = this.staleSinceMs === null ? null : new Date(this.staleSinceMs).toISOString();
    return { projects: this.projects, staleSince, error: this.lastError };
  }

  /** One round, skipped while the machine is busy (the page then says stale since when the skipping began). */
  async refresh(): Promise<void> {
    if (this.running) return;
    this.running = true;
    try {
      const config = await this.deps.readConfig();
      if (this.deps.fiveMinuteLoad() >= config.settings.loadLimit) {
        this.staleSinceMs ??= this.deps.now();
        return;
      }
      const releases = await this.deps.library.releases().catch(() => []);
      const next: ProjectState[] = [];
      for (const project of config.projects) {
        next.push(await refreshProject(this.deps, project, releases));
        this.projects = [...next, ...this.projects.slice(next.length)];
      }
      this.projects = next;
      this.lastError = null;
      this.staleSinceMs = null;
    } catch (error) {
      this.lastError = messageOf(error);
      this.staleSinceMs ??= this.deps.now();
    } finally {
      this.running = false;
    }
  }
}
