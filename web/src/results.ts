// The results artifact a project's CI uploads (the library's `python3 -m ratchets.results`, README "The results artifact"): one JSON
// document per commit, per gate and kind what CI measured. Read here, never recomputed: its tables replace the committed ones, its
// measured counts are the "measured in CI" table.
import type { KindStat, TableSource, TableStats } from "./baselines.ts";
import { decoded, dictionaryOf, isNumber, isRecord, isString, listOf, literal, nullable, optional, shape } from "./decode.ts";
import type { Guard } from "./decode.ts";

export const RESULTS_FILE = "ratchets-results.json";
const SCHEMA = "ratchets-results";
/** Version 2 adds `languages` to a gate (version 1: the page falls back to the registry's declaration); version 3 adds a kind's `reported_not_held` and `kept_by_family` (older: none). */
const SCHEMA_VERSIONS = [1, 2, 3];

/** The family kinds a kept `family` exception row keeps along with its score (python/ratchets/renames.py FAMILY_COMPONENTS, the gate's own list). */
export const FAMILY_COMPONENTS = ["family-clones", "family-concepts", "family-bypass", "family-over-limit", "family-drift"];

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

/** The page's own mark on a kind taken from older results (carry.ts). */
export interface Carried {
  sha: string;
  date: string;
}

export interface KindResult {
  carried?: Carried;
  limit: number | null;
  /** null: could not measure, never 0 */
  measured: { rows: number; total: number } | null;
  /** version 3: the held rows only; older documents counted every measured row past the limit */
  past_limit: KeyValue[] | null;
  /** version 3: rows past the limit outside the gate's held scope (reported, never gated); null when unmeasured; absent in older documents */
  reported_not_held?: KeyValue[] | null;
  /** version 3: the family roots whose rows of this component kind a kept `family` row keeps; absent in older documents */
  kept_by_family?: string[];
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
  /** the languages the gate's baseline holds (version 2: the registry's `table-language` row for it); absent in version 1 */
  languages?: string[];
  kinds: Record<string, KindResult>;
}

export interface ResultsDocument {
  schema: string;
  version: number;
  library: string;
  commit: string | null;
  gates: GateResult[];
}

const sourceFields = { path: nullable(isString), state: literal("read", "measured", "could-not-measure"), reason: nullable(isString) };
const isKeyValues = listOf(shape<KeyValue>({ key: isString, value: isNumber }));
const isExceptionRows = listOf(shape<ExceptionRow>({ key: isString, added: isString, why: isString, limit: nullable(isNumber) }));
const isCarried = shape<Carried>({ sha: isString, date: isString });
const isKindResult = shape<KindResult>({
  carried: optional(isCarried),
  limit: nullable(isNumber),
  measured: nullable(shape<{ rows: number; total: number }>({ rows: isNumber, total: isNumber })),
  past_limit: nullable(isKeyValues),
  reported_not_held: optional(nullable(isKeyValues)),
  kept_by_family: optional(listOf(isString)),
  frozen: isKeyValues,
  exceptions: isExceptionRows,
});
const isGateResult = shape<GateResult>({
  name: isString,
  baseline: shape<SourceState>(sourceFields),
  exceptions: shape<GateResult["exceptions"]>({ ...sourceFields, rows: optional(dictionaryOf(isExceptionRows)) }),
  measured: shape<SourceState>(sourceFields),
  scanned: dictionaryOf(isNumber),
  languages: optional(listOf(isString)),
  kinds: dictionaryOf(isKindResult),
});
export const isResultsDocument: Guard<ResultsDocument> = shape<ResultsDocument>({
  schema: isString,
  version: isNumber,
  library: isString,
  commit: nullable(isString),
  gates: listOf(isGateResult),
});

/** The document, its schema, version and every field checked: an Error naming what is wrong. */
export function parseResults(text: string): ResultsDocument {
  const document: unknown = JSON.parse(text);
  if (!isRecord(document) || document.schema !== SCHEMA) throw new Error(`not a ${SCHEMA} document`);
  if (!SCHEMA_VERSIONS.some((version) => version === document.version)) throw new Error(`${SCHEMA} version ${String(document.version)}, this page reads ${SCHEMA_VERSIONS.join(" and ")}`);
  if (!Array.isArray(document.gates)) throw new Error("no `gates` list");
  return decoded(document, isResultsDocument, SCHEMA);
}

function kindStat(entries: Array<[string, string]>, values: number[]): KindStat {
  return { rows: entries.length, total: values.reduce((sum, value) => sum + value, 0), entries };
}

/** What the registry at the commit declares per table path; a gate of a version 2 document brings its own. */
export type DeclaredLanguages = Record<string, string[]>;

function languagesOf(gate: GateResult, path: string, declared: DeclaredLanguages): string[] {
  return gate.languages ?? declared[path] ?? [];
}

function baselineTable(gate: GateResult, source: TableSource, declared: DeclaredLanguages): TableStats | null {
  if (gate.baseline.path === null || gate.baseline.state !== "read") return null;
  const limits: Record<string, string> = {};
  const kinds: Record<string, KindStat> = {};
  for (const [kind, result] of Object.entries(gate.kinds)) {
    if (result.limit !== null) limits[kind] = String(result.limit);
    if (result.frozen.length > 0) kinds[kind] = kindStat(result.frozen.map((row) => [row.key, String(row.value)]), result.frozen.map((row) => row.value));
  }
  return { path: gate.baseline.path, title: `${gate.name}: the rows its baseline freezes`, role: "baseline", source, languages: languagesOf(gate, gate.baseline.path, declared), limits, kinds };
}

function exceptionTable(gate: GateResult, source: TableSource, declared: DeclaredLanguages): TableStats | null {
  if (gate.exceptions.path === null || gate.exceptions.state !== "read") return null;
  const kinds: Record<string, KindStat> = {};
  const whole = gate.exceptions.rows ?? Object.fromEntries(Object.entries(gate.kinds).map(([kind, result]) => [kind, result.exceptions]));
  for (const [kind, rows] of Object.entries(whole)) {
    if (rows.length > 0) kinds[kind] = { rows: rows.length, total: null, entries: rows.map((row) => [row.key, row.added]) };
  }
  return { path: gate.exceptions.path, title: `${gate.name}: the rows its exception table keeps`, role: "exceptions", source, languages: declared[gate.exceptions.path] ?? gate.languages ?? [], limits: {}, kinds };
}

/** Every gate's baseline and exception table as the page's tables (a table two gates share, once). */
export function tablesOf(document: ResultsDocument, source: TableSource, declared: DeclaredLanguages = {}): TableStats[] {
  const byPath = new Map<string, TableStats>();
  for (const gate of document.gates) {
    for (const table of [baselineTable(gate, source, declared), exceptionTable(gate, source, declared)]) {
      if (table !== null && !byPath.has(table.path)) byPath.set(table.path, table);
    }
  }
  return [...byPath.values()];
}

export interface MeasuredRow {
  gate: string;
  /** the languages the gate's baseline holds; [] when nothing declares them */
  languages?: string[];
  kind: string;
  limit: string;
  /** "could not measure: <reason>" when the gate's rows were missing */
  measured: string;
  pastLimit: string;
  frozen: number;
  exceptions: number;
  /** the rows past the limit that no exception table keeps (`key`); null when past_limit is null (could not measure) */
  remaining: string[] | null;
  /** the remaining rows the baseline does not freeze either: debt added since the kind was introduced; null as `remaining` */
  added: string[] | null;
  /** set when the kind is an older commit's measure */
  carried?: Carried;
  /** the rows past the limit outside the gate's held scope: reported, not held, never remaining; [] where none (or an older document) */
  reportedNotHeld: string[];
}

export const isMeasuredRow: Guard<MeasuredRow> = shape<MeasuredRow>({
  gate: isString,
  languages: optional(listOf(isString)),
  kind: isString,
  limit: isString,
  measured: isString,
  pastLimit: isString,
  frozen: isNumber,
  exceptions: isNumber,
  remaining: nullable(listOf(isString)),
  added: nullable(listOf(isString)),
  carried: optional(isCarried),
  reportedNotHeld: listOf(isString),
});

export const NOT_MEASURED_IN_RUN = "not measured in this run";

/** A kind whose baseline freezes rows past its limit while this run's measure emitted none of the kind (a mutation or coverage measure
 * that only runs on a schedule): not measured, which is not 0 remaining. Nothing frozen and nothing measured is a real 0. The same rule
 * as the library's results.not_measured_in_run, applied here too so a document written before that rule reads the same. */
function notMeasuredInRun(result: KindResult): boolean {
  if (result.measured === null || result.measured.rows > 0) return false;
  return result.frozen.some((row) => result.limit === null || row.value > result.limit);
}

/** No figure for the kind: its gate could not tell, or its measure did not run. */
export function isUnmeasured(result: KindResult): boolean {
  return result.measured === null || notMeasuredInRun(result);
}

export function staleNote({ sha, date }: Carried): string {
  return `not re-measured since ${sha.slice(0, 8)}, ${date}`;
}

function measuredText(gate: GateResult, result: KindResult): string {
  if (result.measured === null) return `could not measure: ${gate.measured.reason ?? "no reason recorded"}`;
  if (notMeasuredInRun(result)) return `${NOT_MEASURED_IN_RUN} (${result.frozen.length} frozen)`;
  const { rows, total } = result.measured;
  const stale = result.carried === undefined ? "" : ` (${staleNote(result.carried)})`;
  return `${total === rows ? String(rows) : `${rows} (sum ${total})`}${stale}`;
}

/** The keys an exception table keeps for the kind: its own rows, and for a family component kind the family roots a kept `family` row keeps
 * (the document's `kept_by_family`, the gate's rule with the row's limit; an older document: every kept family root). */
export function keptKeys(gate: GateResult, kind: string, result: KindResult): Set<string> {
  const own = (gate.exceptions.rows?.[kind] ?? result.exceptions).map((row) => row.key);
  if (!FAMILY_COMPONENTS.includes(kind)) return new Set(own);
  const families = result.kept_by_family ?? (gate.exceptions.rows?.family ?? []).map((row) => row.key);
  return new Set([...own, ...families]);
}

/** Past-limit rows no exception table keeps (frozen rows still count: only an exception takes a row off), from the same lists the document carries (never re-measured). */
function remainingOf(gate: GateResult, kind: string, result: KindResult): string[] | null {
  if (result.past_limit === null || notMeasuredInRun(result)) return null;
  const held = keptKeys(gate, kind, result);
  return result.past_limit.map((row) => row.key).filter((key) => !held.has(key));
}

/** How many frozen rows are past the kind's limit; all of them for a kind with none. */
function frozenPast({ limit, frozen }: KindResult): number {
  return limit === null ? frozen.length : frozen.filter((row) => row.value > limit).length;
}

/** The remaining rows no baseline row freezes. */
function addedOf(gate: GateResult, kind: string, result: KindResult): string[] | null {
  const frozen = new Set(result.frozen.map((row) => row.key));
  return remainingOf(gate, kind, result)?.filter((key) => !frozen.has(key)) ?? null;
}

/** One row per gate and kind: what CI measured beside what is frozen and kept. */
export function measuredRows(document: ResultsDocument, declared: DeclaredLanguages = {}): MeasuredRow[] {
  return document.gates.flatMap((gate) =>
    Object.entries(gate.kinds).map(([kind, result]) => ({
      gate: gate.name,
      languages: gate.baseline.path === null ? (gate.languages ?? []) : languagesOf(gate, gate.baseline.path, declared),
      kind,
      limit: result.limit === null ? "none" : String(result.limit),
      measured: measuredText(gate, result),
      pastLimit: result.past_limit === null || notMeasuredInRun(result) ? "not measured" : String(result.past_limit.length),
      frozen: frozenPast(result),
      exceptions: result.exceptions.length,
      remaining: remainingOf(gate, kind, result),
      added: addedOf(gate, kind, result),
      ...(result.carried === undefined ? {} : { carried: result.carried }),
      reportedNotHeld: (result.reported_not_held ?? []).map((row) => row.key),
    })),
  );
}
