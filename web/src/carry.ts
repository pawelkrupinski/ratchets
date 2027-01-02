// A kind the newest results did not measure (a measure that only runs on a schedule, or a gate that could not tell) keeps the value of
// the newest results that did, marked with their commit and day: dropping it would understate what remains.
import { isUnmeasured } from "./results.ts";
import type { GateResult, KindResult, ResultsDocument } from "./results.ts";

export interface OlderResults {
  sha: string;
  /** YYYY-MM-DD */
  date: string;
  document: ResultsDocument;
}

/** What says where a kind is measured, whatever the gate run that holds it is called. */
function identity(gate: GateResult, kind: string): string {
  return `${gate.baseline.path ?? gate.name}\t${kind}`;
}

/** The older kind result as the current document holds it: measured then, the exception rows of now, marked unless it is this commit's. */
function carried(older: OlderResults, result: KindResult, current: KindResult | undefined, commit: string | null): KindResult {
  const mark = older.sha === commit ? {} : { carried: { sha: older.sha, date: older.date } };
  return { ...result, exceptions: current?.exceptions ?? result.exceptions, ...mark };
}

/** `current` with every kind it did not measure, or does not hold, taken from `older` (newest first). A kind none of them measured stays as it is. */
export function carryForward(current: ResultsDocument, older: OlderResults[]): ResultsDocument {
  const gates = new Map(current.gates.map((gate) => [gate.name, { ...gate, kinds: { ...gate.kinds } }]));
  const holders = new Map(current.gates.flatMap((gate) => Object.keys(gate.kinds).map((kind) => [identity(gate, kind), gate.name] as const)));
  const measured = new Set(current.gates.flatMap((gate) => Object.entries(gate.kinds).filter(([, result]) => !isUnmeasured(result)).map(([kind]) => identity(gate, kind))));
  for (const past of older) {
    for (const gate of past.document.gates) {
      for (const [kind, result] of Object.entries(gate.kinds)) {
        if (isUnmeasured(result) || measured.has(identity(gate, kind))) continue;
        const name = holders.get(identity(gate, kind)) ?? gate.name; // a measure workflow may record the gate under another name
        const held = gates.get(name) ?? { ...gate, name, kinds: {} };
        held.kinds[kind] = carried(past, result, held.kinds[kind], current.commit);
        gates.set(name, held);
        measured.add(identity(gate, kind));
      }
    }
  }
  return { ...current, gates: [...gates.values()] };
}
