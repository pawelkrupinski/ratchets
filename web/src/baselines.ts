// Reads the ratchet tables a repository commits: a baseline (`kind<TAB>key<TAB>value`: the rows FROZEN, grandfathered past a limit and
// only allowed to fall) or an exception table (`kind<TAB>key<TAB>added<TAB>why[<TAB>limit]`, or a coupling exemptions table's
// `kind<TAB>pattern<TAB>limit|exempt<TAB>owner<TAB>why[<TAB>added]`: rows kept on purpose, with a reason).
export interface KindStat {
  rows: number;
  total: number | null;
  entries: Array<[string, string]>;
}

export interface TableSource {
  kind: "committed" | "ci";
  /** the CI run's link, for `ci` */
  link: string | null;
}

export interface TableStats {
  path: string;
  title: string;
  role: "baseline" | "exceptions";
  source: TableSource;
  /** the languages the registry declares for this table (`table-language` row, or the CI gate's own); [] when nothing declares them */
  languages?: string[];
  limits: Record<string, string>;
  kinds: Record<string, KindStat>;
}

const HEADER_LINES = 8;
const TABLE_WORD = /(BASELINE|EXCEPTIONS|EXEMPTIONS)/;
/** A baseline row is exactly `kind key value`; an exception row carries its reason in further cells. */
const BASELINE_CELLS = 3;
export const COMMITTED: TableSource = { kind: "committed", link: null };

function commentLines(text: string): string[] {
  return text.split("\n").filter((line) => line.startsWith("#"));
}

export function isRatchetTable(text: string): boolean {
  return commentLines(text).slice(0, HEADER_LINES).some((line) => TABLE_WORD.test(line));
}

function titleOf(text: string, path: string): string {
  const first = commentLines(text)[0];
  return first === undefined ? path : first.replace(/^#\s*/, "").slice(0, 160);
}

/** An exception table's rows carry a why after the key (`kind key added why`, a coupling exemption's `kind pattern exempt owner why`);
 * a baseline's are `kind key value`, three cells. */
function roleOf(rows: string[]): TableStats["role"] {
  const reasoned = rows.filter((line) => line.split("\t").length > BASELINE_CELLS).length;
  return rows.length > 0 && reasoned * 2 > rows.length ? "exceptions" : "baseline";
}

/** The `limit` row a kind is held to where it has another name: the coupling measure's `new-package-ce` caps every package's `ce`
 * (python/ratchets/results.py LIMIT_ROWS, the same table for CI's results). */
const LIMIT_ROWS: Record<string, string> = { ce: "new-package-ce" };

/** The kind's limit in this table, null when it has none (a frozen kind: every row it holds is past it). */
export function limitOf(table: TableStats, kind: string): number | null {
  const value = table.limits[LIMIT_ROWS[kind] ?? kind];
  return value === undefined || !Number.isFinite(Number(value)) ? null : Number(value);
}

function addRow(kinds: Record<string, KindStat>, kind: string, key: string, value: string): void {
  const stat = (kinds[kind] ??= { rows: 0, total: 0, entries: [] });
  stat.rows += 1;
  stat.entries.push([key, value]);
  const number = Number(value);
  stat.total = stat.total !== null && value !== "" && Number.isFinite(number) ? stat.total + number : null;
}

export function summarizeTable(path: string, text: string, source: TableSource = COMMITTED): TableStats {
  const limits: Record<string, string> = {};
  const kinds: Record<string, KindStat> = {};
  const rows = text.split("\n").filter((line) => line.trim() !== "" && !line.startsWith("#"));
  for (const line of rows) {
    const [kind, key = "", value = ""] = line.split("\t");
    if (kind === "limit") limits[key] = value;
    else addRow(kinds, kind, key, value);
  }
  return { path, title: titleOf(text, path), role: roleOf(rows), source, limits, kinds };
}
