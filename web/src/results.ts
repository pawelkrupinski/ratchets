// The results artifact a project's CI uploads (the library's `python3 -m ratchets.results`, README "The results artifact"): one JSON
// document per commit, per gate and kind what CI measured. Read here, never recomputed: its tables replace the committed ones, its
// measured counts are the "measured in CI" table.
import type { KindStat, TableSource, TableStats } from "./baselines.ts";

export const RESULTS_FILE = "ratchets-results.json";
const SCHEMA = "ratchets-results";
const SCHEMA_VERSION = 1;

export interface SourceState {
  path: string | null;
  state: "read" | "measured" | "could-not-measure";
  reason: string | null;
}

export interface KeyValue {
  key: string;
  value: number;
}

export interface ExceptionRow {
  key: string;
  added: string;
  why: string;
  limit: number | null;
}

export interface KindResult {
  limit: number | null;
  /** null: could not measure, never 0 */
  measured: { rows: number; total: number } | null;
  past_limit: KeyValue[] | null;
  frozen: KeyValue[];
  exceptions: ExceptionRow[];
}

export interface GateResult {
  name: string;
  baseline: SourceState;
  /** `rows`: the whole exception table, every kind (a table several gates share is whole in each) */
  exceptions: SourceState & { rows?: Record<string, ExceptionRow[]> };
  measured: SourceState;
  scanned: Record<string, number>;
  kinds: Record<string, KindResult>;
}

export interface ResultsDocument {
  schema: string;
  version: number;
  library: string;
  commit: string | null;
  gates: GateResult[];
}

/** The document, its schema and version checked: an Error naming what is wrong. */
export function parseResults(text: string): ResultsDocument {
  const document = JSON.parse(text) as Partial<ResultsDocument>;
  if (document.schema !== SCHEMA) throw new Error(`not a ${SCHEMA} document`);
  if (document.version !== SCHEMA_VERSION) throw new Error(`${SCHEMA} version ${String(document.version)}, this page reads ${SCHEMA_VERSION}`);
  if (!Array.isArray(document.gates)) throw new Error("no `gates` list");
  return document as ResultsDocument;
}

function kindStat(entries: Array<[string, string]>, values: number[]): KindStat {
  return { rows: entries.length, total: values.reduce((sum, value) => sum + value, 0), entries };
}

function baselineTable(gate: GateResult, source: TableSource): TableStats | null {
  if (gate.baseline.path === null || gate.baseline.state !== "read") return null;
  const limits: Record<string, string> = {};
  const kinds: Record<string, KindStat> = {};
  for (const [kind, result] of Object.entries(gate.kinds)) {
    if (result.limit !== null) limits[kind] = String(result.limit);
    if (result.frozen.length > 0) kinds[kind] = kindStat(result.frozen.map((row) => [row.key, String(row.value)]), result.frozen.map((row) => row.value));
  }
  return { path: gate.baseline.path, title: `${gate.name}: the rows its baseline freezes`, role: "baseline", source, limits, kinds };
}

function exceptionTable(gate: GateResult, source: TableSource): TableStats | null {
  if (gate.exceptions.path === null || gate.exceptions.state !== "read") return null;
  const kinds: Record<string, KindStat> = {};
  const whole = gate.exceptions.rows ?? Object.fromEntries(Object.entries(gate.kinds).map(([kind, result]) => [kind, result.exceptions]));
  for (const [kind, rows] of Object.entries(whole)) {
    if (rows.length > 0) kinds[kind] = { rows: rows.length, total: null, entries: rows.map((row) => [row.key, row.added]) };
  }
  return { path: gate.exceptions.path, title: `${gate.name}: the rows its exception table keeps`, role: "exceptions", source, limits: {}, kinds };
}

/** Every gate's baseline and exception table as the page's tables (a table two gates share, once). */
export function tablesOf(document: ResultsDocument, source: TableSource): TableStats[] {
  const byPath = new Map<string, TableStats>();
  for (const gate of document.gates) {
    for (const table of [baselineTable(gate, source), exceptionTable(gate, source)]) {
      if (table !== null && !byPath.has(table.path)) byPath.set(table.path, table);
    }
  }
  return [...byPath.values()];
}

export interface MeasuredRow {
  gate: string;
  kind: string;
  limit: string;
  /** "could not measure: <reason>" when the gate's rows were missing */
  measured: string;
  pastLimit: string;
  frozen: number;
  exceptions: number;
  /** the rows past the limit that no baseline freezes and no exception table keeps (`key`); null when past_limit is null (could not measure, or no limit) */
  remaining: string[] | null;
}

function measuredText(gate: GateResult, result: KindResult): string {
  if (result.measured === null) return `could not measure: ${gate.measured.reason ?? "no reason recorded"}`;
  const { rows, total } = result.measured;
  return total === rows ? String(rows) : `${rows} (sum ${total})`;
}

/** Past-limit rows neither frozen nor excepted, from the same lists the document carries (never re-measured). */
function remainingOf(gate: GateResult, kind: string, result: KindResult): string[] | null {
  if (result.past_limit === null) return null;
  const held = new Set([...result.frozen.map((row) => row.key), ...(gate.exceptions.rows?.[kind] ?? result.exceptions).map((row) => row.key)]);
  return result.past_limit.map((row) => row.key).filter((key) => !held.has(key));
}

/** One row per gate and kind: what CI measured beside what is frozen and kept. */
export function measuredRows(document: ResultsDocument): MeasuredRow[] {
  return document.gates.flatMap((gate) =>
    Object.entries(gate.kinds).map(([kind, result]) => ({
      gate: gate.name,
      kind,
      limit: result.limit === null ? "none" : String(result.limit),
      measured: measuredText(gate, result),
      pastLimit: result.past_limit === null ? "not measured" : String(result.past_limit.length),
      frozen: result.frozen.length,
      exceptions: result.exceptions.length,
      remaining: remainingOf(gate, kind, result),
    })),
  );
}
