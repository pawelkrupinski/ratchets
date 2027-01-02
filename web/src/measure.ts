// What a repository's committed ratchet tables say at one commit: read from git, never by running a measure. A repository is "on the
// library" when it holds a `ratchets.tsv` (the registry) or the library itself under vendor/.
import { isRatchetTable, isTableStats, summarizeTable } from "./baselines.ts";
import type { TableStats } from "./baselines.ts";
import type { Git } from "./git.ts";
import { dictionaryOf, isBoolean, isNumber, isString, listOf, optional, shape } from "./decode.ts";
import type { Guard } from "./decode.ts";
import { isRawPin } from "./library.ts";
import type { RawPin } from "./library.ts";

export interface CommitStats {
  sha: string;
  onLibrary: boolean;
  pin: RawPin;
  tables: TableStats[];
  /** the registry's `table-language` rows: table path to its languages (absent in a state saved before they existed) */
  tableLanguages?: Record<string, string[]>;
  trackedFiles: Record<string, number>;
}

export const isCommitStats: Guard<CommitStats> = shape<CommitStats>({
  sha: isString,
  onLibrary: isBoolean,
  pin: isRawPin,
  tables: listOf(isTableStats),
  tableLanguages: optional(dictionaryOf(listOf(isString))),
  trackedFiles: dictionaryOf(isNumber),
});

const REGISTRY = "ratchets.tsv";
const COUNTED_EXTENSIONS = ["scala", "py", "ts", "js", "svelte", "kt", "swift", "nix", "tf", "sh", "rs", "go", "java"];
const CANDIDATE_DIR = /(^|\/)(quality|baselines?|resources)\//;
const CANDIDATE_NAME = /(baseline|exception|exemption)[^/]*\.tsv$/;
const EXCLUDED = /(^|\/)(vendor|fixtures|node_modules)\//;

export function isCandidate(path: string): boolean {
  return path.endsWith(".tsv") && !EXCLUDED.test(path) && (CANDIDATE_DIR.test(path) || CANDIDATE_NAME.test(path));
}

/** The `table` rows and `.tsv`-valued settings the registry names. */
export function registryPaths(registry: string): string[] {
  const rows = registry.split("\n").map((line) => line.split("\t"));
  const named = rows.filter((cells) => cells[0] === "table" || cells[0] === "setting").map((cells) => cells[cells[0] === "table" ? 1 : 2] ?? "");
  return named.filter((path) => path.endsWith(".tsv") && !path.startsWith("/"));
}

/** The registry's `table-language <path> <Language>[,<Language>]` rows: what each table holds, declared once where the table is registered. */
export function registryLanguages(registry: string): Record<string, string[]> {
  const rows = registry.split("\n").map((line) => line.split("\t")).filter((cells) => cells[0] === "table-language" && cells[1] !== undefined && cells[2] !== undefined);
  return Object.fromEntries(rows.map((cells) => [cells[1].trim(), cells[2].split(",").map((name) => name.trim()).filter((name) => name !== "")]));
}

export function countTracked(paths: string[]): Record<string, number> {
  const counts: Record<string, number> = {};
  for (const path of paths) {
    const extension = path.slice(path.lastIndexOf(".") + 1);
    if (COUNTED_EXTENSIONS.includes(extension)) counts[extension] = (counts[extension] ?? 0) + 1;
  }
  return counts;
}

function isOnLibrary(paths: string[]): boolean {
  return paths.some((path) => path === REGISTRY || path === "vendor/ratchets" || path.startsWith("vendor/ratchets/"));
}

const LIBRARY_ENGINE = "python/ratchets/config.py";
const GITLINK = /^160000 commit ([0-9a-f]{40})\t(.+)$/;
const VENDORED = /(^|\/)ratchets\/VENDORED\.tsv$/;
const LIBRARY_URL = /ratchets(\.git)?\s*$/m;

/** The submodule whose `.gitmodules` url names the library, as the commit its gitlink points at. */
async function submodulePin(git: Git, repo: string, sha: string): Promise<RawPin | null> {
  const modules = (await git.catFiles(repo, [`${sha}:.gitmodules`])).get(`${sha}:.gitmodules`);
  if (modules === undefined) return null;
  const sections = modules.split(/\[submodule /).filter((section) => LIBRARY_URL.test(section.split("\n").filter((line) => /url\s*=/.test(line)).join("\n")));
  const path = sections.map((section) => /path\s*=\s*(\S+)/.exec(section)?.[1]).find((value) => value !== undefined);
  if (path === undefined) return null;
  const entry = GITLINK.exec((await git.run(repo, ["ls-tree", sha, path])).trim());
  return entry === null ? null : { kind: "submodule", ref: entry[1] };
}

async function vendoredPin(git: Git, repo: string, sha: string, paths: string[]): Promise<RawPin | null> {
  const file = paths.find((path) => VENDORED.test(path));
  if (file === undefined) return null;
  const text = (await git.catFiles(repo, [`${sha}:${file}`])).get(`${sha}:${file}`) ?? "";
  const row = text.split("\n").map((line) => line.split("\t")).find((cells) => cells[0] === "tag");
  return row?.[1] === undefined ? null : { kind: "vendored", ref: row[1].trim() };
}

/** The library's own checkout: its engine's config module is tracked, so it IS the library, not a consumer pinning it. */
function selfPin(sha: string, paths: string[]): RawPin | null {
  return paths.includes(LIBRARY_ENGINE) ? { kind: "self", ref: sha } : null;
}

async function pinOf(git: Git, repo: string, sha: string, paths: string[]): Promise<RawPin> {
  return selfPin(sha, paths) ?? (await vendoredPin(git, repo, sha, paths)) ?? (await submodulePin(git, repo, sha)) ?? { kind: "none", ref: null };
}

export async function measureCommit(git: Git, repo: string, sha: string): Promise<CommitStats> {
  const listing = await git.run(repo, ["ls-tree", "-r", "--name-only", sha]);
  const paths = listing.split("\n").filter((path) => path !== "");
  const onLibrary = isOnLibrary(paths);
  const pin = await pinOf(git, repo, sha, paths);
  if (!onLibrary) return { sha, onLibrary, pin, tables: [], tableLanguages: {}, trackedFiles: countTracked(paths) };
  const registry = (await git.catFiles(repo, [`${sha}:${REGISTRY}`])).get(`${sha}:${REGISTRY}`) ?? "";
  const named = new Set(registryPaths(registry));
  const tableLanguages = registryLanguages(registry);
  const candidates = paths.filter((path) => isCandidate(path) || named.has(path));
  const contents = await git.catFiles(repo, candidates.map((path) => `${sha}:${path}`));
  const tables = candidates.flatMap((path) => {
    const text = contents.get(`${sha}:${path}`);
    return text !== undefined && isRatchetTable(text) ? [{ ...summarizeTable(path, text), languages: tableLanguages[path] ?? [] }] : [];
  });
  return { sha, onLibrary, pin, tables, tableLanguages, trackedFiles: countTracked(paths) };
}
