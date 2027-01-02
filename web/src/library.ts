// The library's own releases, read from the checkout this page runs from: which tag a pinned commit is, and how far behind the latest.
import { isNumber, isString, literal, nullable, shape } from "./decode.ts";
import type { Guard } from "./decode.ts";
import type { Git } from "./git.ts";
import { warn } from "./log.ts";

const PIN_KINDS = ["submodule", "vendored", "self", "none"] as const;

export interface RawPin {
  kind: (typeof PIN_KINDS)[number];
  /** the pinned commit (submodule), the tag a vendored copy records, or the commit measured (the library itself) */
  ref: string | null;
}

export interface Library {
  /** every release tag, oldest first */
  releases(): Promise<string[]>;
  /** the release tag a commit carries, null when it carries none or this checkout lacks it */
  tagAt(commit: string): Promise<string | null>;
}

export interface PinView {
  kind: RawPin["kind"];
  /** `v0.16.0`, `abc1234` (a commit no release names), or null for none */
  version: string | null;
  /** releases newer than the pinned one; null when unknown */
  behind: number | null;
  latest: string | null;
}

const isPinKind = literal(...PIN_KINDS);
export const isRawPin: Guard<RawPin> = shape<RawPin>({ kind: isPinKind, ref: nullable(isString) });
export const isPinView: Guard<PinView> = shape<PinView>({ kind: isPinKind, version: nullable(isString), behind: nullable(isNumber), latest: nullable(isString) });

const RELEASE = /^v(\d+)\.(\d+)\.(\d+)$/;

function parts(tag: string): number[] {
  return (RELEASE.exec(tag) ?? []).slice(1).map(Number);
}

export function compareReleases(left: string, right: string): number {
  const [a, b] = [parts(left), parts(right)];
  return (a.find((value, index) => value !== b[index]) ?? 0) - (b.find((value, index) => value !== a[index]) ?? 0);
}

export function gitLibrary(git: Git, root: string): Library {
  return {
    async releases() {
      await git.run(root, ["fetch", "--quiet", "--tags", "origin"]).catch((error: unknown) => warn("the library's tags were not fetched, listing the ones here", error));
      const listed = (await git.run(root, ["tag", "--list", "v*"])).split("\n").filter((tag) => RELEASE.test(tag));
      return listed.sort(compareReleases);
    },
    async tagAt(commit) {
      try {
        const tags = (await git.run(root, ["tag", "--points-at", commit])).split("\n").filter((tag) => RELEASE.test(tag));
        return tags.sort(compareReleases).at(-1) ?? null;
      } catch (error) {
        warn(`the release tag of ${commit} was not read`, error);
        return null;
      }
    },
  };
}

export async function viewPin(library: Library, pin: RawPin, releases: string[]): Promise<PinView> {
  const latest = releases.at(-1) ?? null;
  if (pin.kind === "none" || pin.ref === null) return { kind: "none", version: null, behind: null, latest };
  const tag = pin.kind === "vendored" ? pin.ref : await library.tagAt(pin.ref);
  if (pin.kind === "self") return { kind: "self", version: tag ?? pin.ref.slice(0, 8), behind: 0, latest };
  if (tag === null) return { kind: pin.kind, version: pin.ref.slice(0, 8), behind: null, latest };
  const behind = releases.filter((release) => compareReleases(release, tag) > 0).length;
  return { kind: pin.kind, version: tag, behind, latest };
}
