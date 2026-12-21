// Reads the ratchet tables a repository commits: a baseline (`kind<TAB>key<TAB>value`: the rows FROZEN, grandfathered past a limit and
// only allowed to fall) or an exception table (`kind<TAB>key<TAB>added<TAB>why[<TAB>limit]`: rows kept on purpose, with a reason).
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
  limits: Record<string, string>;
  kinds: Record<string, KindStat>;
}

const HEADER_LINES = 8;
const TABLE_WORD = /(BASELINE|EXCEPTIONS|EXEMPTIONS)/;
const DATED = /^\d{4}-\d\d-\d\d$/;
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

/** An exception table's rows are `kind key added why`: a date in the third cell. A baseline's are `kind key value`. */
function roleOf(rows: string[]): TableStats["role"] {
  const dated = rows.filter((line) => DATED.test(line.split("\t")[2] ?? "")).length;
  return rows.length > 0 && dated * 2 > rows.length ? "exceptions" : "baseline";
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
