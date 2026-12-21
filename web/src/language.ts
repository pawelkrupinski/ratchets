// The programming language a ratchet row belongs to, for the page's per-language breakdown. The ONE place the extension map lives.
// A row is `label: key` (label = the gate or table that holds it); the key is a file (`a/b.py`, `a.py:f`, `a.scala|b.scala`), a
// JVM package (`io.x.api`) or a module edge (`a->b`).

export const UNKNOWN_LANGUAGE = "unknown";
/** A JVM gate's package or module key names no file: Scala or Java cannot be told apart from it. */
export const JVM_LANGUAGE = "JVM";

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

function splitRow(row: string): { label: string; key: string } {
  const at = row.indexOf(": ");
  return at < 0 ? { label: "", key: row } : { label: row.slice(0, at), key: row.slice(at + 2) };
}

/** The file part of a key: its first file of a `a|b` pair, without a `:symbol` suffix. */
function fileOf(key: string): string {
  return key.split("|")[0].split(":")[0];
}

function byExtension(file: string): string | null {
  const lower = file.toLowerCase();
  return EXTENSIONS.find(([extension]) => lower.endsWith(extension))?.[1] ?? null;
}

function byGate(label: string): string | null {
  const word = label.toLowerCase().split(WORD_SPLIT).find((candidate) => candidate in GATE_WORDS);
  return word === undefined ? null : GATE_WORDS[word];
}

/** The language of one row (`label: key`); UNKNOWN_LANGUAGE when nothing says, never dropped. */
export function languageOfRow(row: string): string {
  const { label, key } = splitRow(row);
  const file = fileOf(key);
  if (JVM_PACKAGE.test(file) || MODULE_EDGE.test(key)) return JVM_LANGUAGE;
  return byExtension(file) ?? byGate(label) ?? UNKNOWN_LANGUAGE;
}
