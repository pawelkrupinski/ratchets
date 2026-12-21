// The programming language a ratchet row belongs to, for the page's per-language breakdown. The ONE place the extension map lives.
// A row is `label: key` (label = the gate or table that holds it); the key is a file (`a/b.py`, `a.py:f`, `a.scala|b.scala`), a
// directory, a JVM package (`io.x.api`), a module edge (`a->b`) or a measurement's name. A row's language is a FACT, in this order:
//   1. the extension of the file its key names;
//   2. what the key names in the repository (`KeyFiles`: a script's `#!` line, the files under a directory), among the languages
//      the row's table declares;
//   3. the table's own declaration (the registry's `table-language` row; the gate's `languages` in a version 2 results document):
//      a table of one language gives it to every row of it, a table of several gives its first to a key that names no file;
//   4. only for a table that declares nothing (an older consumer): a JVM package or module edge by shape, the gate's name.
// A table that holds no code (a timing baseline) declares MEASUREMENT: a category, not a language.

export const UNKNOWN_LANGUAGE = "unknown";
/** A JVM gate's package or module key names no file: Scala or Java cannot be told apart from it. */
export const JVM_LANGUAGE = "JVM";
/** What a table declares when its rows measure no code (phases of a boot, a tolerance). */
export const MEASUREMENT = "measurement";

/** What the page knows beyond a row's text: the languages each label (table path or gate name) declares, and what keys name. */
export interface LanguageFacts {
  labels: Record<string, string[]>;
  files: Record<string, Record<string, number>>;
}
export const NO_FACTS: LanguageFacts = { labels: {}, files: {} };

/** Longest first: `.scala.html` is Twirl, not HTML. */
const EXTENSIONS: Array<[string, string]> = [
  [".scala.html", "Twirl"], [".twirl", "Twirl"], [".scala", "Scala"], [".sc", "Scala"], [".java", "Java"], [".kt", "Kotlin"], [".kts", "Kotlin"],
  [".py", "Python"], [".tsx", "TypeScript"], [".ts", "TypeScript"], [".mts", "TypeScript"], [".js", "JavaScript"], [".mjs", "JavaScript"], [".cjs", "JavaScript"],
  [".jsx", "JavaScript"], [".svelte", "Svelte"], [".sh", "Shell"], [".bash", "Shell"], [".nix", "Nix"], [".tf", "Terraform"], [".swift", "Swift"],
];

/** The words in a gate or table name that name a language (`shell gate`, `py quality`, `quality/js-quality-baseline.tsv`). */
const GATE_WORDS: Record<string, string> = {
  py: "Python", python: "Python", shell: "Shell", sh: "Shell", bash: "Shell", nix: "Nix", terraform: "Terraform", tf: "Terraform",
  js: "JavaScript", javascript: "JavaScript", ts: "TypeScript", typescript: "TypeScript", scala: "Scala", java: "Java", kotlin: "Kotlin",
  swift: "Swift", svelte: "Svelte",
};

const JVM_PACKAGE = /^(io|com|org|net|dev|app)\.[A-Za-z0-9_]+(\.[A-Za-z0-9_]+)*$/;
const MODULE_EDGE = /^[A-Za-z0-9_-]+->[A-Za-z0-9_-]+$/;
const WORD_SPLIT = /[^a-z0-9]+/;
/** The page's own note after a key held both as frozen and as an exception: no part of the key. */
const DISPLAY_NOTE = / \(also held as the other kind\)$/;

function splitRow(row: string): { label: string; key: string } {
  const at = row.indexOf(": ");
  const key = (at < 0 ? row : row.slice(at + 2)).replace(DISPLAY_NOTE, "");
  return { label: at < 0 ? "" : row.slice(0, at), key };
}

/** The file part of a key: its first file of a `a|b` pair, without a `:symbol` suffix. */
export function fileOfKey(key: string): string {
  return key.split("|")[0].split(":")[0];
}

/** The language a file's extension names; null when it has none or an unknown one. */
export function languageOfFile(file: string): string | null {
  const lower = file.toLowerCase();
  return EXTENSIONS.find(([extension]) => lower.endsWith(extension))?.[1] ?? null;
}

function byGate(label: string): string | null {
  const word = label.toLowerCase().split(WORD_SPLIT).find((candidate) => candidate in GATE_WORDS);
  return word === undefined ? null : GATE_WORDS[word];
}

/** The most numerous of what a key names, among the declared languages when the table declares any. */
function byContent(counts: Record<string, number> | undefined, declared: string[]): string | null {
  const among = Object.entries(counts ?? {}).filter(([language]) => declared.length === 0 || declared.includes(language));
  return among.sort(([a, x], [b, y]) => y - x || a.localeCompare(b))[0]?.[0] ?? null;
}

function byShape(label: string, key: string): string {
  if (JVM_PACKAGE.test(key) || MODULE_EDGE.test(key)) return JVM_LANGUAGE;
  return byGate(label) ?? UNKNOWN_LANGUAGE;
}

/** The language of one row (`label: key`); UNKNOWN_LANGUAGE only for a row of a table that declares none, never dropped. */
export function languageOfRow(row: string, facts: LanguageFacts = NO_FACTS): string {
  const { label, key } = splitRow(row);
  const file = fileOfKey(key);
  const declared = facts.labels[label] ?? [];
  return languageOfFile(file) ?? byContent(facts.files[file], declared) ?? declared[0] ?? byShape(label, key);
}
