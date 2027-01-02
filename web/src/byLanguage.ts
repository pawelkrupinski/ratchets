// The summary split by programming language: each kind's rows per language, and each language's rows per kind. Built from the same
// row lists as the per-kind figures (`countOf`, `remainingOf` over a language's rows), so the languages' sums are the kind's totals
// (rows no language claims are "unknown", never dropped).
import { languageOfRow } from "./language.ts";
import type { LanguageFacts } from "./language.ts";
import type { Point } from "./monitor.ts";
import type { Count, Keep, PastCell, Remaining, RemainingSource } from "./view.ts";
import { allKinds, countOf, remainingOf, remainingRows, rowsOf } from "./view.ts";

/** One language's share of a kind, or a language's total over kinds. */
export interface Slice {
  remaining: Remaining;
  added: Remaining;
  /** kinds whose remaining CI could not tell for this language (a total only; their rows are in no figure): not zero */
  unmeasuredKinds: number;
  frozen: Count;
  exceptions: Count;
}

export interface KindSlice {
  kind: string;
  slice: Slice;
}

export interface LanguageGroup {
  language: string;
  total: Slice;
  kinds: KindSlice[];
}

const MEASURES = ["frozen", "exceptions"] as const;

/** What the points declare and name, newest first winning: each table's and gate's languages by label, what keys name by file. */
export function factsOf(points: Point[]): LanguageFacts {
  const facts: LanguageFacts = { labels: {}, files: {} };
  for (const point of [...points].reverse()) addFactsOf(point, facts);
  return facts;
}

function addFactsOf(point: Point, facts: LanguageFacts): void {
  const labels = [...(point.stats?.tables ?? []).map((table): [string, string[]] => [table.path, table.languages ?? []]), ...(point.measured?.rows ?? []).map((row): [string, string[]] => [row.gate, row.languages ?? []])];
  for (const [label, languages] of labels) facts.labels[label] = languages;
  Object.assign(facts.files, point.keyFiles ?? {});
}

function languagesOf(points: Point[], kind: string, facts: LanguageFacts): string[] {
  const rows = points.flatMap((point) => [...(remainingRows(point, kind, "unknown", () => true).rows ?? []), ...MEASURES.flatMap((measure) => rowsOf(point, kind, measure, () => true))]);
  return [...new Set(rows.map((row) => languageOfRow(row, facts)))].sort();
}

function keepLanguage(language: string, facts: LanguageFacts): Keep {
  return (row) => languageOfRow(row, facts) === language;
}

function sliceOf(points: Point[], kind: string, language: string, facts: LanguageFacts): Slice {
  const keep = keepLanguage(language, facts);
  return { remaining: remainingOf(points, kind, keep), added: remainingOf(points, kind, keep, "added"), unmeasuredKinds: 0, frozen: countOf(points, null, kind, "frozen", keep), exceptions: countOf(points, null, kind, "exceptions", keep) };
}

/** A kind's languages, each with its share of the kind (languages sort by name). */
export function languageSlices(points: Point[], kind: string, facts: LanguageFacts = factsOf(points)): Array<{ language: string; slice: Slice }> {
  return languagesOf(points, kind, facts).map((language) => ({ language, slice: sliceOf(points, kind, language, facts) }));
}

function pastValue(cell: PastCell, now: number): number | null {
  if (cell.state === "unavailable") return null;
  if (cell.state === "absent") return 0;
  return cell.state === "same" ? now : Number(cell.text);
}

/** The cell of the total at one point: the slices' values summed; unavailable when any is, absent when all are. */
function sumCell(cells: PastCell[], nows: number[], nowTotal: number): PastCell {
  const first = cells[0];
  if (cells.some((cell) => cell.state === "unavailable")) return { ...first, state: "unavailable", text: "not measured", delta: 0 };
  if (cells.every((cell) => cell.state === "absent")) return first;
  const total = cells.reduce((sum, cell, index) => sum + (pastValue(cell, nows[index]) ?? 0), 0);
  return total === nowTotal ? { ...first, state: "same", text: "=", delta: 0 } : { ...first, state: "differs", text: String(total), delta: nowTotal - total };
}

function sumPast(slices: Array<{ now: number; past: PastCell[] }>, nowTotal: number, pointCount: number): PastCell[] {
  if (slices.length === 0) return [];
  return Array.from({ length: pointCount }, (_, index) => sumCell(slices.map((slice) => slice.past[index]), slices.map((slice) => slice.now), nowTotal));
}

function sumCount(counts: Count[], pointCount: number): Count {
  const now = counts.reduce((sum, count) => sum + count.now, 0);
  return { now, local: null, rows: counts.flatMap((count) => count.rows), heldUnderLimit: counts.flatMap((count) => count.heldUnderLimit), past: sumPast(counts, now, pointCount) };
}

function sumRemaining(parts: Remaining[], pointCount: number): Remaining {
  const measured = parts.filter((part) => part.now !== null).map((part) => ({ now: part.now ?? 0, past: part.past }));
  const now = measured.reduce((sum, part) => sum + part.now, 0);
  const source: RemainingSource = parts.some((part) => part.source === "committed") ? "committed" : "ci";
  const known = parts.length > 0 && measured.length === 0 ? null : now;
  return { now: known, rows: parts.flatMap((part) => part.rows), source, past: sumPast(measured, now, pointCount) };
}

/** A language's total over its kinds. `now` is the sum of the kinds CI could tell; the others are counted in `unmeasuredKinds`. */
export function totalOf(slices: Slice[], pointCount: number): Slice {
  return {
    remaining: sumRemaining(slices.map((slice) => slice.remaining), pointCount),
    added: sumRemaining(slices.map((slice) => slice.added), pointCount),
    unmeasuredKinds: slices.filter((slice) => slice.remaining.now === null).length,
    frozen: sumCount(slices.map((slice) => slice.frozen), pointCount),
    exceptions: sumCount(slices.map((slice) => slice.exceptions), pointCount),
  };
}

/** Every language with its total and its kinds, folded by the page where its remaining is exactly 0 (see `isFolded`). */
export function languageGroups(points: Point[], local: Point | null): LanguageGroup[] {
  if (points[0].stats === null) return [];
  const byLanguage = new Map<string, KindSlice[]>();
  const facts = factsOf(points);
  for (const kind of allKinds(points, local)) {
    for (const { language, slice } of languageSlices(points, kind, facts)) byLanguage.set(language, [...(byLanguage.get(language) ?? []), { kind, slice }]);
  }
  return [...byLanguage.entries()].sort(([a], [b]) => a.localeCompare(b)).map(([language, kinds]) => ({ language, total: totalOf(kinds.map((entry) => entry.slice), points.length - 1), kinds }));
}

/** Folded (collapsed): remaining is exactly 0 and nothing is unmeasured. Not measured is not zero. */
export function isFolded(slice: Slice): boolean {
  return slice.remaining.now === 0 && slice.unmeasuredKinds === 0;
}
