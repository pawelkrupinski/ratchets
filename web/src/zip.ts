// A minimal zip reader (stored and deflated entries), enough for a CI artifact: `name -> bytes`.
import { inflateRawSync } from "node:zlib";

const END_SIGNATURE = 0x06054b50;
const CENTRAL_SIGNATURE = 0x02014b50;
const END_FIXED_SIZE = 22;

function endOffset(zip: Buffer): number {
  for (let offset = zip.length - END_FIXED_SIZE; offset >= 0; offset -= 1) {
    if (zip.readUInt32LE(offset) === END_SIGNATURE) return offset;
  }
  throw new Error("not a zip: no end-of-directory record");
}

function dataOf(zip: Buffer, localOffset: number, method: number, compressedSize: number): Buffer {
  const start = localOffset + 30 + zip.readUInt16LE(localOffset + 26) + zip.readUInt16LE(localOffset + 28);
  const raw = zip.subarray(start, start + compressedSize);
  if (method === 0) return raw;
  if (method === 8) return inflateRawSync(raw);
  throw new Error(`zip entry compression method ${method} is not supported`);
}

export function readZip(zip: Buffer): Map<string, Buffer> {
  const end = endOffset(zip);
  const count = zip.readUInt16LE(end + 10);
  const files = new Map<string, Buffer>();
  let offset = zip.readUInt32LE(end + 16);
  for (let index = 0; index < count; index += 1) {
    if (zip.readUInt32LE(offset) !== CENTRAL_SIGNATURE) throw new Error("zip central directory is malformed");
    const nameLength = zip.readUInt16LE(offset + 28);
    const name = zip.subarray(offset + 46, offset + 46 + nameLength).toString();
    if (!name.endsWith("/")) files.set(name, dataOf(zip, zip.readUInt32LE(offset + 42), zip.readUInt16LE(offset + 10), zip.readUInt32LE(offset + 20)));
    offset += 46 + nameLength + zip.readUInt16LE(offset + 30) + zip.readUInt16LE(offset + 32);
  }
  return files;
}
