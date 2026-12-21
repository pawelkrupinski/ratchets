// Helpers the tests share: temp git repositories with an `origin`, and a zip builder.
import { execFileSync } from "node:child_process";
import { mkdirSync, mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { deflateRawSync } from "node:zlib";

export const FROZEN_TABLE = "# THE EXAMPLE BASELINE (a fixture)\nlimit\tcognitive\t15\ncognitive\ta.py:f\t20\ncognitive\ta.py:g\t18\ncognitive\tb.py:h\t30\n";
export const EXCEPTION_TABLE = "# THE EXAMPLE EXCEPTIONS TABLE (a fixture)\ncognitive\tc.py:k\t2026-12-01\tparser: one long switch\ncognitive\td.py:m\t2026-12-02\tgenerated: tables\n";

function git(cwd: string, ...args: string[]): string {
  return execFileSync("git", ["-c", "user.name=t", "-c", "user.email=t@example.test", ...args], { cwd, encoding: "utf8" });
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
