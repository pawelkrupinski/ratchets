// The page: server-rendered HTML, one section per project, tabs switched by /app.js.
import type { PinView } from "./library.ts";
import type { Point, ProjectState } from "./monitor.ts";
import { isFolded, languageGroups, languageSlices } from "./byLanguage.ts";
import type { LanguageGroup, Slice } from "./byLanguage.ts";
import { summaryRows, tableViews } from "./view.ts";
import type { Count, KindRow, PastCell, Remaining, SummaryRow, TableView } from "./view.ts";

export interface PageData {
  projects: ProjectState[];
  staleSince: string | null;
  error: string | null;
  /** when the shown state was last measured, while it is the one saved by a previous run and nothing has refreshed it yet */
  restoredFrom?: string | null;
  libraryVersion: string;
}

const AMPERSAND = /&/g;
const ANGLE_OR_QUOTE = /[<>"]/g;
const ESCAPES: Record<string, string> = { "<": "&lt;", ">": "&gt;", '"': "&quot;" };
type Measure = "frozen" | "exceptions";

export function escapeHtml(text: string): string {
  return text.replace(AMPERSAND, "&amp;").replace(ANGLE_OR_QUOTE, (character) => ESCAPES[character]);
}

function pastCellHtml(cell: PastCell): string {
  const title = escapeHtml(cell.title);
  if (cell.state !== "differs") return `<td class="past ${cell.state}" title="${title}">${escapeHtml(cell.text)}</td>`;
  const direction = cell.delta > 0 ? "rise" : "fall";
  const sign = cell.delta > 0 ? "+" : "";
  return `<td class="past differs" title="${title}">${escapeHtml(cell.text)} <span class="${direction}">now ${sign}${cell.delta}</span></td>`;
}

function entriesHtml(row: KindRow): string {
  if (row.entries.length === 0) return "";
  const lines = row.entries.map(([key, value]) => `<tr><td>${escapeHtml(key)}</td><td>${escapeHtml(value)}</td></tr>`);
  return `<details><summary>rows</summary><table class="entries">${lines.join("")}</table></details>`;
}

function kindHtml(row: KindRow): string {
  return `<tr><th>${escapeHtml(row.kind)}${entriesHtml(row)}</th><td class="now">${escapeHtml(row.now)}</td>${row.past.map(pastCellHtml).join("")}</tr>`;
}

function tableHtml(view: TableView, pointLabels: string[]): string {
  const heads = ["kind", "now", ...pointLabels].map((label) => `<th>${escapeHtml(label)}</th>`).join("");
  const limits = view.limits === "" ? "" : `<p class="limits">limits: ${escapeHtml(view.limits)}</p>`;
  const changes = view.limitChanges.map((change) => `<p class="limits rise">${escapeHtml(change)}</p>`).join("");
  const role = view.role === "baseline" ? "frozen" : "exceptions";
  const source = view.sourceLink === null ? view.source : `<a href="${escapeHtml(view.sourceLink)}">${view.source}</a>`;
  return `<article><h3>${escapeHtml(view.path)} <small>${role}, source: ${source}</small></h3><p class="title">${escapeHtml(view.title)}</p>${limits}${changes}<table><tr>${heads}</tr>${view.kinds.map(kindHtml).join("")}</table></article>`;
}

function trackedHtml(point: Point): string {
  const files = Object.entries(point.stats?.trackedFiles ?? {}).map(([extension, count]) => `${extension} ${count}`);
  return files.length === 0 ? "" : `<p class="tracked">tracked files: ${escapeHtml(files.join(", "))}</p>`;
}

function sourceNote(point: Point): string {
  if (point.ci === null) return "";
  const link = point.ci.runUrl === null ? "" : ` <a href="${escapeHtml(point.ci.runUrl)}">CI run</a>`;
  return ` <span class="source ${point.ci.state}">CI: ${escapeHtml(point.ci.detail)}${link}</span>`;
}

function pointNotes(points: Point[], local: Point | null): string {
  const notes = (local === null ? points : [...points, local]).map((point) => {
    const detail = point.sha === null ? point.problem : `${point.sha.slice(0, 8)} ${point.committedAt ?? ""}`;
    const extra = point.sha !== null && point.problem !== null ? ` <span class="rise">${escapeHtml(point.problem)}</span>` : "";
    return `<li><b>${escapeHtml(point.label)}</b> ${escapeHtml(detail ?? "")}${extra}${sourceNote(point)}</li>`;
  });
  return `<ul class="points">${notes.join("")}</ul>`;
}

export function pinText(pin: PinView | null): string {
  if (pin === null) return "not measured";
  if (pin.version === null) return "not on the library";
  if (pin.kind === "self") return `this is the library: ${pin.version}`;
  const how = pin.kind === "submodule" ? "submodule" : "vendored";
  if (pin.behind === null || pin.latest === null) return `${pin.version} (${how}; no release tag found for it)`;
  const behind = pin.behind === 0 ? "the latest release" : `${pin.behind} release${pin.behind === 1 ? "" : "s"} behind ${pin.latest}`;
  return `${pin.version} (${how}) — ${behind}`;
}

function pinCell(now: PinView | null, point: Point): string {
  if (point.pin === null && /commit that old$/.test(point.problem ?? "")) return `<span class="same">no commit that old</span>`;
  const changed = pinText(point.pin) !== pinText(now);
  return changed ? `<span class="rise">${escapeHtml(pinText(point.pin))}</span>` : `<span class="same">=</span>`;
}

function pinLine(project: ProjectState): string {
  const [now, ...past] = project.points;
  const earlier = past.map((point) => `${escapeHtml(point.label)}: ${pinCell(now.pin, point)}`).join(" · ");
  return `<p class="pin">ratchets library: <b>${escapeHtml(pinText(now.pin))}</b> · ${earlier}</p>`;
}

function overviewHtml(projects: ProjectState[]): string {
  const rows = projects.map((project) => {
    const [now, ...past] = project.points;
    const cells = past.map((point) => `<td>${pinCell(now.pin, point)}</td>`).join("");
    return `<tr><th>${escapeHtml(project.name)}</th><td class="now">${escapeHtml(pinText(now.pin))}</td>${cells}</tr>`;
  });
  const labels = (projects[0]?.points ?? []).slice(1).map((point) => `<th>${escapeHtml(point.label)}</th>`).join("");
  return `<section class="tab" id="tab-overview"><h2>overview <small>the ratchets library version each project pins</small></h2><table><tr><th>project</th><th>now</th>${labels}</tr>${rows.join("")}</table></section>`;
}

function rowListId(project: string, kind: string, measure: Measure | "remaining" | "not-held" | "new"): string {
  return `rows-${project}-${kind}-${measure}`.replace(/[^A-Za-z0-9_-]/g, "_");
}

function linkOrNumber(count: number, anchor: string | null, listed = count): string {
  return listed === 0 || anchor === null ? String(count) : `<a href="#${anchor}">${count}</a>`;
}

function countHtml(count: Count, anchor: string | null, both: string[], measure: Measure): string {
  const local = count.local === null ? "" : ` <span class="local" title="the local main checkout is at another commit">local main ${count.local.sha.slice(0, 8)}: ${count.local.value}</span>`;
  const note = both.length === 0 ? "" : ` <span class="both" title="held both frozen and as an exception">${both.length} in both</span>`;
  return `<td class="now ${measure}">${linkOrNumber(count.now, anchor, count.now + count.heldUnderLimit.length)}${note}${local}</td>${count.past.map(pastCellHtml).join("")}`;
}

function remainingHead(remaining: Remaining, anchor: string | null): string {
  return remaining.now === null ? "not measured" : linkOrNumber(remaining.now, anchor);
}

function remainingClass(remaining: Remaining): string {
  if (remaining.now === null) return "unavailable";
  return remaining.now > 0 ? "bad" : "";
}

function unmeasuredNote(kinds: number): string {
  return kinds === 0 ? "" : ` <span class="unmeasured-kinds" title="CI could not tell the remaining rows of these kinds">+ not measured (${kinds} kind${kinds === 1 ? "" : "s"})</span>`;
}

/** `unmeasuredKinds` (a language's total): kinds CI could not tell are no figure here, and are said. */
function remainingHtml(remaining: Remaining, anchor: string | null, unmeasuredKinds = 0, extra = ""): string {
  const derived = remaining.source === "committed" && remaining.now !== null;
  const title = derived ? ` title="derived from the committed baselines and exception tables: CI kept no results for this commit"` : "";
  return `<td class="now remaining ${remainingClass(remaining)}${derived ? " derived" : ""}"${title}>${remainingHead(remaining, anchor)}${derived ? "<sup>c</sup>" : ""}${unmeasuredNote(unmeasuredKinds)}${extra}</td>${remaining.past.map(pastCellHtml).join("")}`;
}

function addedHtml(added: Remaining, anchor: string | null): string {
  return `<td class="now new ${remainingClass(added)}">${remainingHead(added, anchor)}</td>${added.past.map(pastCellHtml).join("")}`;
}

function staleHtml(stale: string | null): string {
  return stale === null ? "" : ` <span class="stale">${escapeHtml(stale)}</span>`;
}

function sliceCells(slice: Slice): string {
  return `${remainingHtml(slice.remaining, null, slice.unmeasuredKinds)}${countHtml(slice.frozen, null, [], "frozen")}${countHtml(slice.exceptions, null, [], "exceptions")}${addedHtml(slice.added, null)}`;
}

function toggleHtml(label: string, open: boolean): string {
  return `<button type="button" class="toggle" aria-expanded="${open}" aria-label="${escapeHtml(label)}"></button>`;
}

function subRowHtml(name: string, slice: Slice, className: string): string {
  const zero = isFolded(slice) ? " zero" : "";
  return `<tr class="${className}${zero}"><th>${escapeHtml(name)}</th>${sliceCells(slice)}</tr>`;
}

/** A kind's list of `gate: key` rows under one heading (remaining, or reported, not held); nothing where there are none. */
function keyListHtml(project: string, kind: string, id: "remaining" | "not-held" | "new", title: string, rows: string[]): string {
  if (rows.length === 0) return "";
  const items = rows.map((entry) => `<li>${escapeHtml(entry)}</li>`);
  return `<div class="rowlist" id="${rowListId(project, kind, id)}"><h4>${escapeHtml(kind)}: ${title} (${rows.length})</h4><ul>${items.join("")}</ul></div>`;
}

function notHeldNote(count: number, anchor: string | null): string {
  return count === 0 ? "" : ` <span class="not-held" title="past the limit but outside the gate's held scope: reported, never gated, not in remaining">+ ${linkOrNumber(count, anchor)} reported, not held</span>`;
}

function rowListHtml(project: string, row: SummaryRow, measure: Measure): string {
  const count: Count = row[measure];
  if (count.rows.length === 0 && count.heldUnderLimit.length === 0) return "";
  const note = (entry: string) => (row.both.some((key) => entry.endsWith(`: ${key}`)) ? " <i>(also held as the other kind)</i>" : "");
  const items = count.rows.map((entry) => `<li>${escapeHtml(entry)}${note(entry)}</li>`);
  const held = count.heldUnderLimit.length === 0 ? "" : `<h5>held at or under the limit, not counted (${count.heldUnderLimit.length})</h5><ul>${count.heldUnderLimit.map((entry) => `<li>${escapeHtml(entry)}</li>`).join("")}</ul>`;
  return `<div class="rowlist" id="${rowListId(project, row.kind, measure)}"><h4>${escapeHtml(row.kind)}: ${measure} (${count.rows.length})</h4><ul>${items.join("")}</ul>${held}</div>`;
}

function summaryHead(project: ProjectState, first: string): string {
  const labels = project.points.slice(1).map((point) => `<th>${escapeHtml(point.label)}</th>`).join("");
  const group = (title: string) => `<th>${title}</th>${labels}`;
  return `<tr><th>${first}</th>${group("remaining now")}${group("frozen now")}${group("exceptions now")}${group("new now")}</tr>`;
}

/** A kind's row, collapsed, with a sub-row per language in the same columns (hidden until its toggle opens them). */
function kindGroupHtml(project: ProjectState, row: SummaryRow): string {
  const languages = languageSlices(project.points, row.kind);
  const toggle = languages.length === 0 ? "" : toggleHtml(`${row.kind}: per language`, false);
  const head = `<tr class="kind"><th>${toggle}${escapeHtml(row.kind)}</th>${remainingHtml(row.remaining, rowListId(project.name, row.kind, "remaining"), 0, `${staleHtml(row.stale)}${notHeldNote(row.notHeld.now, rowListId(project.name, row.kind, "not-held"))}`)}${countHtml(row.frozen, rowListId(project.name, row.kind, "frozen"), row.both, "frozen")}${countHtml(row.exceptions, rowListId(project.name, row.kind, "exceptions"), row.both, "exceptions")}${addedHtml(row.added, rowListId(project.name, row.kind, "new"))}</tr>`;
  const subs = languages.map(({ language, slice }) => subRowHtml(language, slice, "lang")).join("");
  return `<tbody class="group">${head}${subs}</tbody>`;
}

/** A language's total row and its kinds' rows; open where something remains (or is not measured), folded where remaining is exactly 0. */
function languageGroupHtml(group: LanguageGroup): string {
  const open = !isFolded(group.total);
  const head = `<tr class="kind"><th>${toggleHtml(`${group.language}: per kind`, open)}${escapeHtml(group.language)}</th>${sliceCells(group.total)}</tr>`;
  const subs = group.kinds.map(({ kind, slice }) => subRowHtml(kind, slice, "lang")).join("");
  return `<tbody class="group${open ? " open" : ""}">${head}${subs}</tbody>`;
}

export function summaryHtml(project: ProjectState): string {
  const rows = summaryRows(project.points, project.local);
  if (rows.length === 0) return "";
  const lists = rows.flatMap((row) => [keyListHtml(project.name, row.kind, "remaining", "remaining", row.remaining.rows), keyListHtml(project.name, row.kind, "new", "new", row.added.rows), keyListHtml(project.name, row.kind, "not-held", "reported, not held", row.notHeld.rows), rowListHtml(project.name, row, "frozen"), rowListHtml(project.name, row, "exceptions")]);
  const legend = "remaining = rows past the limit not covered by an exception; frozen rows count (from the CI results, rows inside the gate's held scope only: rows past the limit it reads but does not hold, e.g. test files, are shown beside it as \"reported, not held\" and are never remaining; <sup>c</sup> = derived from the committed tables where CI kept no results; not measured where CI could not tell); frozen = baseline rows past the kind's limit, grandfathered (the ratchet only lets them fall; rows held at or under the limit are listed, not counted); exceptions = rows an exception table keeps with a reason; never added together; new = remaining rows no baseline freezes either (debt added since the kind was introduced; CI's only); a kind the commit's results did not measure keeps the newest older measure, marked not re-measured since. Open a kind for its languages (a row's language is its file's extension; a package or module row is JVM; none known is unknown)";
  const perKind = `<article class="summary"><h3>per kind <small>${legend}</small></h3><table>${summaryHead(project, "kind")}${rows.map((row) => kindGroupHtml(project, row)).join("")}</table>${lists.join("")}</article>`;
  const groups = languageGroups(project.points, project.local);
  const note = "a language whose remaining is exactly 0 is folded; not measured is not 0 and stays open";
  const perLanguage = groups.length === 0 ? "" : `<article class="summary languages"><h3>per language <small>${note}</small></h3><table>${summaryHead(project, "language")}${groups.map(languageGroupHtml).join("")}</table></article>`;
  return perKind + perLanguage;
}

export function measuredHtml(point: Point): string {
  if (point.measured === null) return "";
  const heads = ["gate", "kind", "limit", "measured rows", "past the limit", "reported, not held", "frozen", "exceptions"].map((label) => `<th>${label}</th>`).join("");
  const lines = point.measured.rows.map((row) => {
    const unmeasured = row.measured.startsWith("could not measure") ? " unmeasured" : "";
    const cells = [row.limit, row.measured, row.pastLimit, String(row.reportedNotHeld.length), String(row.frozen), String(row.exceptions)].map((text, index) => `<td class="${index === 1 ? `now${unmeasured}` : "now"}">${escapeHtml(text)}</td>`);
    return `<tr><th>${escapeHtml(row.gate)}</th><th>${escapeHtml(row.kind)}</th>${cells.join("")}</tr>`;
  });
  const legend = `source: CI, measured by library ${escapeHtml(point.measured.library)}; past the limit counts every held measured row above it, frozen and excepted ones included; reported, not held counts those outside the gate's held scope`;
  return `<article class="measured"><h3>measured in CI <small>${legend}</small></h3><table><tr>${heads}</tr>${lines.join("")}</table></article>`;
}

function projectHtml(project: ProjectState): string {
  const now = project.points[0];
  const body = now.stats === null
    ? `<p class="unmeasured">COULD NOT MEASURE: ${escapeHtml(now.problem ?? "no reason recorded")}</p>`
    : !now.stats.onLibrary
      ? `<p class="unmeasured">not on the library: no ratchets.tsv and no vendored library at this commit</p>`
      : summaryHtml(project) + measuredHtml(now) + tableViews(project.points).map((view) => tableHtml(view, project.points.slice(1).map((point) => point.label))).join("");
  const heading = `<h2>${escapeHtml(project.name)} <small>${escapeHtml(project.path)}</small></h2>`;
  return `<section class="tab" id="tab-${escapeHtml(project.name)}">${heading}${pinLine(project)}${pointNotes(project.points, project.local)}${trackedHtml(now)}${body}</section>`;
}

function banner(data: PageData): string {
  const stale = data.staleSince === null ? "" : `<p class="banner">stale since ${escapeHtml(data.staleSince)}: the laptop is busy: only CI's results are read, nothing is measured locally</p>`;
  const error = data.error === null ? "" : `<p class="banner">last refresh failed: ${escapeHtml(data.error)}</p>`;
  const empty = data.projects.length === 0 ? `<p class="banner">no project measured yet</p>` : "";
  const restored = data.restoredFrom == null ? "" : `<p class="banner">showing the state saved by the previous run, measured ${escapeHtml(data.restoredFrom)}; refreshing</p>`;
  return restored + stale + error + empty;
}

export function renderPage(data: PageData): string {
  const overviewTab = `<a href="#overview" data-tab="tab-overview">overview</a>`;
  const tabs = data.projects.map((project) => `<a href="#${escapeHtml(project.name)}" data-tab="tab-${escapeHtml(project.name)}">${escapeHtml(project.name)}</a>`);
  const head = `<meta charset="utf-8"><meta http-equiv="refresh" content="300"><title>ratchets</title><link rel="stylesheet" href="/style.css">`;
  const header = `<header><h1>ratchets <small>${escapeHtml(data.libraryVersion)}</small></h1><nav>${overviewTab}${tabs.join("")}</nav></header>`;
  return `<!doctype html><html><head>${head}</head><body>${header}${banner(data)}<main>${overviewHtml(data.projects)}${data.projects.map(projectHtml).join("")}</main><script src="/app.js"></script></body></html>`;
}
