// Helpers the tests share: temp git repositories with an `origin`, and a zip builder.
import { execFileSync } from "node:child_process";
import { mkdirSync, mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { deflateRawSync } from "node:zlib";
import type { ResultsDocument } from "../src/results.ts";

export const FROZEN_TABLE = "# THE EXAMPLE BASELINE (a fixture)\nlimit\tcognitive\t15\ncognitive\ta.py:f\t20\ncognitive\ta.py:g\t18\ncognitive\tb.py:h\t30\n";
export const EXCEPTION_TABLE = "# THE EXAMPLE EXCEPTIONS TABLE (a fixture)\ncognitive\tc.py:k\t2026-12-01\tparser: one long switch\ncognitive\td.py:m\t2026-12-02\tgenerated: tables\n";

function git(cwd: string, ...args: string[]): string {
  // No signing: a fixture repository must not reach for the developer's signing key (a signed commit waited forever).
  return execFileSync("git", ["-c", "user.name=t", "-c", "user.email=t@example.test", "-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false", ...args], { cwd, encoding: "utf8" });
}

/** A clone of a bare origin holding `files` on `main`; returns the clone's path. */
export function repositoryWith(files: Record<string, string>): string {
  const root = mkdtempSync(join(tmpdir(), "ratchets-web-"));
  const origin = join(root, "origin.git");
  git(root, "init", "--bare", "-b", "main", origin);
  const work = join(root, "work");
  git(root, "clone", "--quiet", origin, work);
  git(work, "checkout", "-b", "main");
  for (const [path, text] of Object.entries(files)) {
    mkdirSync(dirname(join(work, path)), { recursive: true });
    writeFileSync(join(work, path), text);
  }
  git(work, "add", ".");
  git(work, "commit", "--quiet", "-m", "fixture");
  git(work, "push", "--quiet", "origin", "main");
  git(work, "fetch", "--quiet", "origin");
  return work;
}

export function zipOf(files: Record<string, string>): Buffer {
  const locals: Buffer[] = [];
  const centrals: Buffer[] = [];
  let offset = 0;
  for (const [name, text] of Object.entries(files)) {
    const data = deflateRawSync(Buffer.from(text));
    const nameBytes = Buffer.from(name);
    const local = Buffer.alloc(30);
    local.writeUInt32LE(0x04034b50, 0);
    local.writeUInt16LE(8, 8);
    local.writeUInt32LE(data.length, 18);
    local.writeUInt32LE(text.length, 22);
    local.writeUInt16LE(nameBytes.length, 26);
    const central = Buffer.alloc(46);
    central.writeUInt32LE(0x02014b50, 0);
    central.writeUInt16LE(8, 10);
    central.writeUInt32LE(data.length, 20);
    central.writeUInt32LE(text.length, 24);
    central.writeUInt16LE(nameBytes.length, 28);
    central.writeUInt32LE(offset, 42);
    locals.push(local, nameBytes, data);
    centrals.push(central, nameBytes);
    offset += 30 + nameBytes.length + data.length;
  }
  const directory = Buffer.concat(centrals);
  const end = Buffer.alloc(22);
  end.writeUInt32LE(0x06054b50, 0);
  end.writeUInt16LE(Object.keys(files).length, 10);
  end.writeUInt32LE(directory.length, 12);
  end.writeUInt32LE(offset, 16);
  return Buffer.concat([...locals, directory, end]);
}

/** A results document as `python3 -m ratchets.results` writes it: one gate measured over q/baseline.tsv (a JVM rows file's four
 * cognitive rows, one more frozen than committed) and one gate CI could not measure. */
export function resultsDocument(version = 1): ResultsDocument {
  const read = (path: string) => ({ path, state: "read" as const, reason: null });
  return {
    schema: "ratchets-results",
    version,
    library: "0.23.0",
    commit: "a".repeat(40),
    gates: [
      {
        name: "complexity",
        baseline: read("q/baseline.tsv"),
        exceptions: {
          ...read("q/exceptions.tsv"),
          rows: {
            cognitive: [{ key: "c.py:k", added: "2026-12-01", why: "parser: one long switch", limit: 25 }],
            family: [{ key: "x.Family", added: "2026-12-02", why: "generated: one family per wire message", limit: 3 }],
          },
        },
        measured: { path: "target/quality/rows.tsv", state: "measured", reason: null },
        scanned: { sources: 40 },
        kinds: {
          cognitive: {
            limit: 15,
            measured: { rows: 6, total: 150 },
            past_limit: [{ key: "a.py:f", value: 20 }, { key: "a.py:g", value: 18 }, { key: "b.py:h", value: 30 }, { key: "z.py:z", value: 40 }],
            frozen: [{ key: "a.py:f", value: 20 }, { key: "a.py:g", value: 18 }, { key: "b.py:h", value: 30 }, { key: "z.py:z", value: 40 }],
            exceptions: [{ key: "c.py:k", added: "2026-12-01", why: "parser: one long switch", limit: 25 }],
          },
        },
      },
      {
        name: "coupling",
        baseline: read("q/coupling.tsv"),
        exceptions: { path: null, state: "read", reason: null },
        measured: { path: "target/coupling/rows.tsv", state: "could-not-measure", reason: "no file target/coupling/rows.tsv" },
        scanned: {},
        kinds: { fanout: { limit: 9, measured: null, past_limit: null, frozen: [{ key: "x.A", value: 12 }], exceptions: [] } },
      },
    ],
  };
}
