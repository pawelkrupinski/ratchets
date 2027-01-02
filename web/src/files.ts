// Reading a file that may not be there: absence is an answer, every other failure keeps its cause.
import { readFile } from "node:fs/promises";
import { isRecord } from "./decode.ts";

/** The file's text, null when there is no such file; rejects when it is there and cannot be read. */
export async function readIfPresent(path: string): Promise<string | null> {
  try {
    return await readFile(path, "utf8");
  } catch (error) {
    if (isRecord(error) && error.code === "ENOENT") return null;
    throw error;
  }
}
