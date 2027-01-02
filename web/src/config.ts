// The local config: which repositories to show and how. `web.tsv` rows are `<name><TAB><key><TAB><value>`; blank and `#` lines are
// skipped. The name `*` carries the page's own settings. README.md ("The web page") documents every key; web/example/web.tsv is an example.
export interface Project {
  name: string;
  path: string;
  /** the main branch's name; null = the remote's default branch */
  branch: string | null;
  /** `owner/name` of the repository whose CI to read; null = from the git remote */
  ciRepo: string | null;
  /** the artifact holding a commit's results; `{sha}` is replaced */
  ciArtifact: string;
}

export interface Settings {
  port: number;
  bind: string;
  loadLimit: number;
  refreshMinutes: number;
  cacheDir: string | null;
}

export interface WebConfig {
  settings: Settings;
  projects: Project[];
}

export const DEFAULT_ARTIFACT = "ratchets-results-{sha}";
const DEFAULT_REFRESH_MINUTES = 15;
const DEFAULTS: Settings = { port: 8795, bind: "127.0.0.1", loadLimit: 14, refreshMinutes: DEFAULT_REFRESH_MINUTES, cacheDir: null };
const PROJECT_KEYS = ["path", "branch", "ci-repo", "ci-artifact"];
const SETTING_KEYS = ["port", "bind", "load-limit", "refresh-minutes", "cache-dir"];

function expandHome(path: string, home: string): string {
  return path === "~" || path.startsWith("~/") ? home + path.slice(1) : path;
}

function readRows(text: string): Array<[string, string, string]> {
  const lines = text.split("\n").filter((line) => line.trim() !== "" && !line.trimStart().startsWith("#"));
  return lines.map((line, index) => {
    const cells = line.split("\t").map((cell) => cell.trim());
    if (cells.length !== 3 || cells.some((cell) => cell === "")) throw new Error(`row ${index + 1}: not name<TAB>key<TAB>value: ${line}`);
    return [cells[0], cells[1], cells[2]];
  });
}

function numeric(key: string, value: string): number {
  const number = Number(value);
  if (!Number.isFinite(number) || number <= 0) throw new Error(`${key} must be a positive number: ${value}`);
  return number;
}

function applySetting(settings: Settings, key: string, value: string, home: string): Settings {
  if (!SETTING_KEYS.includes(key)) throw new Error(`unknown setting ${key}`);
  const table: Record<string, Partial<Settings>> = {
    port: { port: numeric(key, value) },
    bind: { bind: value },
    "load-limit": { loadLimit: numeric(key, value) },
    "refresh-minutes": { refreshMinutes: numeric(key, value) },
    "cache-dir": { cacheDir: expandHome(value, home) },
  };
  return { ...settings, ...table[key] };
}

function buildProject(name: string, facts: Map<string, string>, home: string): Project {
  const path = facts.get("path");
  if (path === undefined) throw new Error(`project ${name} has no path row`);
  return {
    name,
    path: expandHome(path, home),
    branch: facts.get("branch") ?? null,
    ciRepo: facts.get("ci-repo") ?? null,
    ciArtifact: facts.get("ci-artifact") ?? DEFAULT_ARTIFACT,
  };
}

export function parseWebConfig(text: string, home: string): WebConfig {
  let settings = DEFAULTS;
  const facts = new Map<string, Map<string, string>>();
  for (const [name, key, value] of readRows(text)) {
    if (name === "*") {
      settings = applySetting(settings, key, value, home);
      continue;
    }
    if (!PROJECT_KEYS.includes(key)) throw new Error(`project ${name}: unknown key ${key}`);
    facts.set(name, (facts.get(name) ?? new Map<string, string>()).set(key, value));
  }
  return { settings, projects: [...facts].map(([name, rows]) => buildProject(name, rows, home)) };
}

/** The fallback: the `repo` rows of a bump table (`<name> repo <path>`), every other row ignored. */
export function importConsumers(text: string, home: string): WebConfig {
  const lines = text.split("\n").filter((line) => line.trim() !== "" && !line.trimStart().startsWith("#"));
  const projects = lines.flatMap((line) => {
    const cells = line.split("\t").map((cell) => cell.trim());
    const isRepo = cells.length === 3 && cells[1] === "repo" && cells[0] !== "*";
    return isRepo ? [buildProject(cells[0], new Map([["path", cells[2]]]), home)] : [];
  });
  return { settings: DEFAULTS, projects };
}
