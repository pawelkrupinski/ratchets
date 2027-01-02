// Measured commits are kept by (project, commit, page version): a commit is measured once. Values are plain JSON.
import { mkdir, writeFile } from "node:fs/promises";
import { join } from "node:path";
import { readIfPresent } from "./files.ts";
import { warn } from "./log.ts";

export interface Cache {
  /** the value kept under `key`, unchecked; null when none is kept or it cannot be read */
  get(key: string): Promise<unknown>;
  put(key: string, value: unknown): Promise<void>;
}

export function cacheKey(...parts: string[]): string {
  return parts.join("-").replace(/[^A-Za-z0-9._-]/g, "_");
}

export function fileCache(directory: string): Cache {
  return {
    async get(key) {
      const path = join(directory, `${key}.json`);
      try {
        const text = await readIfPresent(path);
        if (text === null) return null;
        const value: unknown = JSON.parse(text);
        return value;
      } catch (error) {
        warn(`cache entry ${path} is unreadable, measuring again`, error);
        return null;
      }
    },
    async put(key, value) {
      await mkdir(directory, { recursive: true });
      await writeFile(join(directory, `${key}.json`), JSON.stringify(value));
    },
  };
}
