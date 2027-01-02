// The last measured state on disk: written atomically after each project, read at start so a restart shows the previous numbers at once.
import { mkdir, rename, writeFile } from "node:fs/promises";
import { dirname } from "node:path";
import { decoded, isNumber, isRecord, listOf, shape } from "./decode.ts";
import { readIfPresent } from "./files.ts";
import { warn } from "./log.ts";
import { isProjectState } from "./monitor.ts";
import type { ProjectState, StateStore } from "./monitor.ts";

const STATE_VERSION = 1;

interface StateFile {
  version: number;
  projects: ProjectState[];
}

const isStateFile = shape<StateFile>({ version: isNumber, projects: listOf(isProjectState) });

/** The projects a state file's text holds; [] for another version's, an Error for anything else. */
function projectsIn(text: string): ProjectState[] {
  const saved: unknown = JSON.parse(text);
  if (!isRecord(saved)) throw new Error("not a state document");
  return saved.version === STATE_VERSION ? decoded(saved, isStateFile, "state").projects : [];
}

/** A file store: a missing, malformed or other-version file loads as no state, never an error; one that cannot be read is said. */
export function fileState(path: string): StateStore {
  return {
    async load() {
      try {
        const text = await readIfPresent(path);
        return text === null ? [] : projectsIn(text);
      } catch (error) {
        warn(`the saved state ${path} is unreadable, starting without it`, error);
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
