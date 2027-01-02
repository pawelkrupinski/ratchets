// The comparison of one project's points: per table and kind, the value now and, where it differs, a day and a week ago.
import type { KindStat, TableStats } from "./baselines.ts";
import { limitOf } from "./baselines.ts";
import type { Point } from "./monitor.ts";
import { FAMILY_COMPONENTS, NOT_MEASURED_IN_RUN, staleNote } from "./results.ts";

export interface PastCell {
  label: string;
  /** "same" when equal to now, "absent" when that point holds no such table, "unavailable" when it was not measured. */
  state: "same" | "differs" | "absent" | "unavailable";
  text: string;
  delta: number;
  title: string;
}

export interface KindRow {
  kind: string;
  now: string;
  entries: Array<[string, string]>;
  past: PastCell[];
}

export interface TableView {
  path: string;
  title: string;
  role: string;
  source: string;
  sourceLink: string | null;
  limits: string;
  limitChanges: string[];
  kinds: KindRow[];
}

function describe(stat: KindStat | undefined): string {
  if (stat === undefined) return "0";
  return stat.total !== null && stat.total !== stat.rows ? `${stat.rows} (sum ${stat.total})` : String(stat.rows);
}

function deltaOf(now: KindStat | undefined, past: KindStat | undefined): number {
  const rowDelta = (now?.rows ?? 0) - (past?.rows ?? 0);
  return rowDelta !== 0 ? rowDelta : (now?.total ?? 0) - (past?.total ?? 0);
}

function cellBase(point: Point): Pick<PastCell, "label" | "delta" | "title"> {
  return { label: point.label, delta: 0, title: point.sha ?? point.problem ?? "" };
}

const NO_COMMIT_THAT_OLD = /^no origin\/.* commit that old$/;

function unavailable(point: Point): PastCell | null {
  if (point.stats === null && NO_COMMIT_THAT_OLD.test(point.problem ?? "")) return { ...cellBase(point), state: "absent", text: "no commit that old" };
  return point.stats === null ? { ...cellBase(point), state: "unavailable", text: "not measured" } : null;
}

function pastCell(point: Point, kind: string, table: string, now: KindStat | undefined): PastCell {
  const base = cellBase(point);
  const missing = unavailable(point);
  if (missing !== null || point.stats === null) return missing ?? { ...base, state: "unavailable", text: "not measured" };
  const held = point.stats.tables.find((candidate) => candidate.path === table);
  if (held === undefined) return { ...base, state: "absent", text: "no table" };
  const past = held.kinds[kind];
  if (describe(past) === describe(now) && deltaOf(now, past) === 0) return { ...base, state: "same", text: "=" };
  return { ...base, state: "differs", text: describe(past), delta: deltaOf(now, past) };
}

function limitText(limits: Record<string, string>): string {
  return Object.entries(limits).map(([kind, value]) => `${kind} ${value}`).join(", ");
}

function limitChanges(now: TableStats, past: Point[]): string[] {
  return past.flatMap((point) => {
    const held = point.stats?.tables.find((candidate) => candidate.path === now.path);
    if (held === undefined) return [];
    const changed = Object.keys({ ...now.limits, ...held.limits }).filter((kind) => now.limits[kind] !== held.limits[kind]);
    return changed.map((kind) => `${kind} limit was ${held.limits[kind] ?? "absent"} ${point.label}`);
  });
}

function kindsOf(table: TableStats, past: Point[]): string[] {
  const names = new Set(Object.keys(table.kinds));
  for (const point of past) {
    const held = point.stats?.tables.find((candidate) => candidate.path === table.path);
    for (const kind of Object.keys(held?.kinds ?? {})) names.add(kind);
  }
  return [...names].sort();
}

export function tableViews(points: Point[]): TableView[] {
  const [now, ...past] = points;
  if (now.stats === null) return [];
  return now.stats.tables.map((table) => ({
    path: table.path,
    title: table.title,
    role: table.role,
    source: table.source.kind === "ci" ? "CI" : "committed file",
    sourceLink: table.source.link,
    limits: limitText(table.limits),
    limitChanges: limitChanges(table, past),
    kinds: kindsOf(table, past).map((kind) => ({
      kind,
      now: describe(table.kinds[kind]),
      entries: table.kinds[kind]?.entries ?? [],
      past: past.map((point) => pastCell(point, kind, table.path, table.kinds[kind])),
    })),
  }));
}

// ---- the summary: per kind, FROZEN (rows a baseline holds) and EXCEPTIONS (rows an exception table keeps) as two counts ----

export interface LocalCount {
  sha: string;
  value: number;
}

export interface Count {
  now: number;
  /** the local main's count, only when it differs from the remote's (which stays the primary number) */
  local: LocalCount | null;
  /** the rows of the count now, `table: key` */
  rows: string[];
  /** frozen only: the baseline rows held at or under the kind's limit (guard rows, no debt), listed and never counted */
  heldUnderLimit: string[];
  past: PastCell[];
}

/** Rows past the limit in no exception table (frozen rows count), from CI's results; `now` is null where CI could not tell. */
export interface Remaining {
  now: number | null;
  /** `gate: key` (CI) or `table: key` (committed) */
  rows: string[];
  source: RemainingSource;
  past: PastCell[];
}

/** Rows past the limit the gate reads but does not hold (a test file of a language held on its production files): reported, never remaining. CI's only; no committed table says it. */
export interface NotHeld {
  now: number;
  /** `gate: key` */
  rows: string[];
}

export interface SummaryRow {
  kind: string;
  remaining: Remaining;
  /** the remaining rows no baseline freezes (debt added since the kind was introduced); CI's only */
  added: Remaining;
  /** "not re-measured since ..." where CI's figure is an older commit's */
  stale: string | null;
  notHeld: NotHeld;
  frozen: Count;
  exceptions: Count;
  /** keys the kind holds both frozen and as an exception */
  both: string[];
}

type Measure = "frozen" | "exceptions";

/** Which rows (`label: key`) a slice of the summary keeps: every row, or one language's. */
export type Keep = (row: string) => boolean;
const ALL_ROWS: Keep = () => true;

/** A baseline row is frozen debt only when its value is past the table's limit for the kind; a kind with no limit row is a frozen
 * kind (every row is past it, as results.py documents). A row that is no number is counted (it cannot be shown to be under). */
function pastLimit(table: TableStats, kind: string, value: string): boolean {
  const limit = limitOf(table, kind);
  const number = Number(value);
  return limit === null || value === "" || !Number.isFinite(number) || number > limit;
}

function tableRows(point: Point, kind: string, role: TableStats["role"], keep: Keep, wanted: (table: TableStats, value: string) => boolean): string[] {
  const tables = (point.stats?.tables ?? []).filter((table) => table.role === role);
  return tables.flatMap((table) => (table.kinds[kind]?.entries ?? []).filter(([, value]) => wanted(table, value)).map(([key]) => `${table.path}: ${key}`)).filter(keep);
}

/** The rows a measure counts: frozen = baseline rows past the kind's limit; exceptions = every exception-table row. */
export function rowsOf(point: Point, kind: string, measure: Measure, keep: Keep): string[] {
  return measure === "frozen" ? tableRows(point, kind, "baseline", keep, (table, value) => pastLimit(table, kind, value)) : tableRows(point, kind, "exceptions", keep, () => true);
}

/** The baseline rows of the kind held at or under its limit: shown beside the frozen rows, never counted. */
export function heldUnderLimitOf(point: Point, kind: string, keep: Keep): string[] {
  return tableRows(point, kind, "baseline", keep, (table, value) => !pastLimit(table, kind, value));
}

function keysOf(rows: string[]): Set<string> {
  return new Set(rows.map((row) => row.slice(row.indexOf(": ") + 2)));
}

function holdsKind(point: Point, kind: string): boolean {
  return (point.stats?.tables ?? []).some((table) => kind in table.kinds);
}

function countCell(point: Point, kind: string, measure: Measure, now: number, keep: Keep): PastCell {
  const base = cellBase(point);
  const missing = unavailable(point);
  if (missing !== null) return missing;
  if (!holdsKind(point, kind)) return { ...base, state: "absent", text: "no such kind" };
  const past = rowsOf(point, kind, measure, keep).length;
  return past === now ? { ...base, state: "same", text: "=" } : { ...base, state: "differs", text: String(past), delta: now - past };
}

function localCount(local: Point | null, kind: string, measure: Measure, now: number, keep: Keep): LocalCount | null {
  if (local === null || local.sha === null || local.stats === null || !holdsKind(local, kind)) return null;
  const value = rowsOf(local, kind, measure, keep).length;
  return value === now ? null : { sha: local.sha, value };
}

export function countOf(points: Point[], local: Point | null, kind: string, measure: Measure, keep: Keep = ALL_ROWS): Count {
  const rows = rowsOf(points[0], kind, measure, keep);
  const past = points.slice(1).map((point) => countCell(point, kind, measure, rows.length, keep));
  const heldUnderLimit = measure === "frozen" ? heldUnderLimitOf(points[0], kind, keep) : [];
  return { now: rows.length, local: localCount(local, kind, measure, rows.length, keep), rows, heldUnderLimit, past };
}

/** How a remaining figure was obtained: CI's own measure, or derived from the commit's committed tables. */
export type RemainingSource = "ci" | "committed";

const DERIVED_NOTE = "derived from the commit's committed baselines and exception tables (CI kept no results for it; assumes its gates passed), not measured";

/** The kind's remaining rows at a point from the committed tables: the baseline rows past the kind's limit (all of a kind with no
 * limit row: a frozen kind) that no exception table keeps. null when no baseline of the point holds the kind. */
function derivedRows(point: Point, kind: string, unlisted: NoBaselineRow): string[] | null {
  const tables = point.stats?.tables ?? [];
  const baselines = tables.filter((table) => table.role === "baseline" && kind in table.kinds);
  if (baselines.length === 0) return unlisted === "none-remain" && point.stats?.onLibrary === true ? [] : null;
  const keeping = FAMILY_COMPONENTS.includes(kind) ? [kind, "family"] : [kind]; // a kept family row keeps its components
  const excepted = new Set(tables.filter((table) => table.role === "exceptions").flatMap((table) => keeping.flatMap((name) => (table.kinds[name]?.entries ?? []).map(([key]) => key))));
  return baselines.flatMap((table) => {
    const limit = limitOf(table, kind);
    const past = table.kinds[kind].entries.filter(([key, value]) => !excepted.has(key) && (limit === null || Number(value) > limit));
    return past.map(([key]) => `${table.path}: ${key}`);
  });
}

/** What a kind no baseline of the commit holds a row of leaves: nothing to fix, where some gate counts the kind (nothing is frozen);
 * else nothing is known. */
type NoBaselineRow = "none-remain" | "unknown";

interface RemainingRows {
  rows: string[] | null;
  source: RemainingSource;
}

/** Which of CI's row lists a figure counts: every remaining row, or only those no baseline freezes. */
export type Figure = "remaining" | "added";

/** The kind's rows of a figure at a point: CI's, null where a gate could not tell; derived from the committed tables where CI measured
 * nothing (`added` is never derived: only a measure says a row is new). */
export function remainingRows(point: Point, kind: string, unlisted: NoBaselineRow, keep: Keep, figure: Figure = "remaining"): RemainingRows {
  const all = figure === "remaining" ? allRemainingRows(point, kind, unlisted) : addedRows(point, kind);
  return { rows: all.rows === null ? null : all.rows.filter(keep), source: all.source };
}

function allRemainingRows(point: Point, kind: string, unlisted: NoBaselineRow): RemainingRows {
  const gates = (point.measured?.rows ?? []).filter((row) => row.kind === kind);
  if (gates.length === 0) return { rows: derivedRows(point, kind, unlisted), source: "committed" };
  if (gates.some((row) => row.remaining === null && (row.measured.startsWith("could not measure") || row.measured.startsWith(NOT_MEASURED_IN_RUN)))) return { rows: null, source: "ci" };
  if (gates.some((row) => row.remaining === null)) return { rows: derivedRows(point, kind, unlisted), source: "committed" }; // a library before 0.24.5 wrote no past_limit for a kind with no limit row
  return { rows: gates.flatMap((row) => (row.remaining ?? []).map((key) => `${row.gate}: ${key}`)), source: "ci" };
}

function addedRows(point: Point, kind: string): RemainingRows {
  const gates = (point.measured?.rows ?? []).filter((row) => row.kind === kind);
  if (gates.length === 0 || gates.some((row) => row.added === null)) return { rows: null, source: "ci" };
  return { rows: gates.flatMap((row) => (row.added ?? []).map((key) => `${row.gate}: ${key}`)), source: "ci" };
}

function staleOf(point: Point, kind: string): string | null {
  const notes = (point.measured?.rows ?? []).filter((row) => row.kind === kind).flatMap((row) => (row.carried === undefined ? [] : [staleNote(row.carried)]));
  return notes.length === 0 ? null : [...new Set(notes)].join("; ");
}

/** The kind's rows reported, not held, in CI's results at a point. */
export function notHeldOf(point: Point, kind: string): NotHeld {
  const rows = (point.measured?.rows ?? []).filter((row) => row.kind === kind).flatMap((row) => row.reportedNotHeld.map((key) => `${row.gate}: ${key}`));
  return { now: rows.length, rows };
}

function remainingCell(point: Point, kind: string, now: number | null, keep: Keep, figure: Figure): PastCell {
  const base = cellBase(point);
  const missing = unavailable(point);
  if (missing !== null) return missing;
  const { rows, source } = remainingRows(point, kind, "unknown", keep, figure);
  const titled = source === "committed" ? { ...base, title: `${base.title} ${DERIVED_NOTE}` } : base;
  if (rows === null) return holdsKind(point, kind) || source === "ci" ? { ...titled, state: "unavailable", text: "not measured" } : { ...titled, state: "absent", text: "no such kind" };
  if (now === null) return { ...titled, state: "differs", text: String(rows.length), delta: 0 };
  return rows.length === now ? { ...titled, state: "same", text: "=" } : { ...titled, state: "differs", text: String(rows.length), delta: now - rows.length };
}

export function remainingOf(points: Point[], kind: string, keep: Keep = ALL_ROWS, figure: Figure = "remaining"): Remaining {
  const { rows, source } = remainingRows(points[0], kind, "none-remain", keep, figure); // the kind is in the page's rows: some gate counts it
  const now = rows === null ? null : rows.length;
  return { now, rows: rows ?? [], source, past: points.slice(1).map((point) => remainingCell(point, kind, now, keep, figure)) };
}

function kindsIn(point: Point): string[] {
  return [...(point.stats?.tables ?? []).flatMap((table) => Object.keys(table.kinds)), ...(point.measured?.rows ?? []).map((row) => row.kind)];
}

export function allKinds(points: Point[], local: Point | null): string[] {
  return [...new Set((local === null ? points : [...points, local]).flatMap(kindsIn))].sort();
}

export function summaryRows(points: Point[], local: Point | null = null): SummaryRow[] {
  if (points[0].stats === null) return [];
  return allKinds(points, local).map((kind) => {
    const frozen = countOf(points, local, kind, "frozen");
    const exceptions = countOf(points, local, kind, "exceptions");
    const exceptionKeys = keysOf(exceptions.rows);
    return { kind, remaining: remainingOf(points, kind), added: remainingOf(points, kind, ALL_ROWS, "added"), stale: staleOf(points[0], kind), notHeld: notHeldOf(points[0], kind), frozen, exceptions, both: [...keysOf(frozen.rows)].filter((key) => exceptionKeys.has(key)) };
  });
}
