// Measured commits are kept by (project, commit, page version): a commit is measured once. Values are plain JSON.
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { join } from "node:path";

export interface Cache {
  get(key: string): Promise<unknown>;
  put(key: string, value: unknown): Promise<void>;
}

export function cacheKey(...parts: string[]): string {
  return parts.join("-").replace(/[^A-Za-z0-9._-]/g, "_");
}

export function fileCache(directory: string): Cache {
  return {
    async get(key) {
      try {
        return JSON.parse(await readFile(join(directory, `${key}.json`), "utf8")) as unknown;
      } catch {
        return null;
      }
    },
    async put(key, value) {
      await mkdir(directory, { recursive: true });
      await writeFile(join(directory, `${key}.json`), JSON.stringify(value));
    },
  };
}
