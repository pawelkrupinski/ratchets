// The last measured state on disk: written atomically after each project, read at start so a restart shows the previous numbers at once.
import { mkdir, readFile, rename, writeFile } from "node:fs/promises";
import { dirname } from "node:path";
import type { ProjectState, StateStore } from "./monitor.ts";

const STATE_VERSION = 1;

interface StateFile {
  version: number;
  projects: ProjectState[];
}

/** A file store: a missing, malformed or other-version file loads as no state, never an error. */
export function fileState(path: string): StateStore {
  return {
    async load() {
      try {
        const saved = JSON.parse(await readFile(path, "utf8")) as Partial<StateFile>;
        return saved.version === STATE_VERSION && Array.isArray(saved.projects) ? saved.projects : [];
      } catch {
        return [];
      }
    },
    async save(projects) {
      await mkdir(dirname(path), { recursive: true });
      const temporary = `${path}.${process.pid}.tmp`;
      await writeFile(temporary, JSON.stringify({ version: STATE_VERSION, projects } satisfies StateFile));
      await rename(temporary, path);
    },
  };
}
