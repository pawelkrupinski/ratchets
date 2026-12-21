// What a row's key names when it is no file with a known extension: a tracked script with no extension (its `#!` line says the language)
// or a directory (the languages of the tracked files under it). Read from git at the row's commit, never guessed from the name.
import type { Git } from "./git.ts";
import { fileOfKey, languageOfFile } from "./language.ts";

/** file or directory -> how many files of each language it names (a script: one). */
export type KeyFiles = Record<string, Record<string, number>>;

const SHEBANG_LANGUAGES: Array<[RegExp, string]> = [[/\bpython/, "Python"], [/\b(ba|z|da)?sh\b/, "Shell"], [/\bnode\b/, "JavaScript"]];
const NAMES_NO_FILE = /[\s*]|->/;

function shebangLanguage(text: string): string | null {
  const first = text.split("\n", 1)[0];
  return first.startsWith("#!") ? (SHEBANG_LANGUAGES.find(([pattern]) => pattern.test(first))?.[1] ?? null) : null;
}

function underDirectory(paths: string[], directory: string): Record<string, number> {
  const counts: Record<string, number> = {};
  for (const path of paths) {
    const language = path.startsWith(`${directory}/`) ? languageOfFile(path) : null;
    if (language !== null) counts[language] = (counts[language] ?? 0) + 1;
  }
  return counts;
}

/** How many files of each language one key names: a tracked script by its `#!` line, a directory by the files under it. */
function languageCounts(file: string, paths: string[], tracked: Set<string>, contents: Map<string, string>, sha: string): Record<string, number> {
  if (!tracked.has(file)) return underDirectory(paths, file);
  const language = shebangLanguage(contents.get(`${sha}:${file}`) ?? "");
  return language === null ? {} : { [language]: 1 };
}

/** The files and directories the keys name that carry no extension, with their languages; those naming nothing tracked are absent. */
export async function keyFiles(git: Git, repo: string, sha: string, keys: string[]): Promise<KeyFiles> {
  const wanted = [...new Set(keys.map(fileOfKey))].filter((file) => file !== "" && !NAMES_NO_FILE.test(file) && languageOfFile(file) === null);
  if (wanted.length === 0) return {};
  const paths = (await git.run(repo, ["ls-tree", "-r", "--name-only", sha])).split("\n").filter((path) => path !== "");
  const tracked = new Set(paths);
  const contents = await git.catFiles(repo, wanted.filter((file) => tracked.has(file)).map((file) => `${sha}:${file}`));
  const counted = wanted.map((file): [string, Record<string, number>] => [file, languageCounts(file, paths, tracked, contents, sha)]);
  return Object.fromEntries(counted.filter(([, counts]) => Object.keys(counts).length > 0));
}
