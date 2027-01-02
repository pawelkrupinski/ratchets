// The git seam: every repository read goes through it, under nice, so tests hand a fake in.
import { execFile, spawn } from "node:child_process";
import { isRecord } from "./decode.ts";

export interface Git {
  run(repo: string, args: string[]): Promise<string>;
  /** The contents of each `<rev>:<path>` spec, by spec; a spec that names no blob is absent. */
  catFiles(repo: string, specs: string[]): Promise<Map<string, string>>;
}

const MAX_OUTPUT = 256 * 1024 * 1024;

function runGit(repo: string, args: string[]): Promise<string> {
  return new Promise((resolve, reject) => {
    const options = { cwd: repo, maxBuffer: MAX_OUTPUT };
    execFile("nice", ["-n", "19", "git", ...args], options, (error, stdout, stderr) =>
      error ? reject(Object.assign(new Error(`git ${args[0]}: ${stderr.trim() || error.message}`), { status: error.code })) : resolve(stdout),
    );
  });
}

/** Whether `error` is a git run's that exited with `status`: how git says "no such thing", apart from failing. */
export function exitedWith(error: unknown, status: number): boolean {
  return isRecord(error) && error.status === status;
}

function parseBatch(output: Buffer, specs: string[]): Map<string, string> {
  const found = new Map<string, string>();
  let offset = 0;
  for (const spec of specs) {
    const lineEnd = output.indexOf("\n", offset);
    const header = output.subarray(offset, lineEnd).toString();
    const size = Number(header.split(" ")[2]);
    offset = lineEnd + 1;
    if (header.endsWith(" missing") || !Number.isFinite(size)) continue;
    found.set(spec, output.subarray(offset, offset + size).toString());
    offset += size + 1;
  }
  return found;
}

function catBatch(repo: string, specs: string[]): Promise<Map<string, string>> {
  return new Promise((resolve, reject) => {
    const child = spawn("nice", ["-n", "19", "git", "cat-file", "--batch"], { cwd: repo });
    const chunks: Buffer[] = [];
    child.stdout.on("data", (chunk: Buffer) => chunks.push(chunk));
    child.on("error", reject);
    child.on("close", (code) =>
      code === 0 ? resolve(parseBatch(Buffer.concat(chunks), specs)) : reject(new Error(`git cat-file exited ${code}`)),
    );
    child.stdin.end(specs.join("\n") + "\n");
  });
}

export const nodeGit: Git = {
  run: runGit,
  catFiles: (repo, specs) => (specs.length === 0 ? Promise.resolve(new Map()) : catBatch(repo, specs)),
};
