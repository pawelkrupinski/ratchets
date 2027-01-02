// The CI source: the results a project's CI uploaded for a commit, as the artifact `ratchets-results-<sha>` (the name is a row of the
// project's config) holding `ratchets-results.json` (results.ts). GitHub through `gh`; any other host is "unsupported".
import { execFile } from "node:child_process";
import type { Project } from "./config.ts";
import { decodeJson, isBoolean, isNumber, isString, listOf, literal, nullable, optional, shape } from "./decode.ts";
import type { Guard } from "./decode.ts";
import { messageOf } from "./log.ts";
import { isResultsDocument, parseResults, RESULTS_FILE } from "./results.ts";
import type { ResultsDocument } from "./results.ts";
import { readZip } from "./zip.ts";

const CI_STATES = ["ok", "not-finished", "no-artifact", "unreadable", "unavailable", "unsupported"] as const;

export type CiState = (typeof CI_STATES)[number];

export interface CiResults {
  state: CiState;
  detail: string;
  runUrl: string | null;
  /** the results document, for `ok` */
  results: ResultsDocument | null;
}

export const isCiState = literal(...CI_STATES);
export const isCiResults: Guard<CiResults> = shape<CiResults>({ state: isCiState, detail: isString, runUrl: nullable(isString), results: nullable(isResultsDocument) });

export interface CiSource {
  results(project: Project, remoteUrl: string | null, sha: string): Promise<CiResults>;
}

/** Runs `gh api <path>` and returns the body bytes; rejects when gh is missing, not logged in or the call fails. */
export type GhApi = (path: string) => Promise<Buffer>;

const GITHUB_REMOTE = /github\.com[:/]([^/\s]+\/[^/\s]+?)(?:\.git)?\/?$/;

function outcome(state: CiState, detail: string, runUrl: string | null = null, results: ResultsDocument | null = null): CiResults {
  return { state, detail, runUrl, results };
}

export function ownerAndName(project: Project, remoteUrl: string | null): string | null {
  return project.ciRepo ?? (remoteUrl === null ? null : (GITHUB_REMOTE.exec(remoteUrl.trim())?.[1] ?? null));
}

interface ArtifactList {
  artifacts: Array<{ id: number; expired: boolean; workflow_run?: { id: number } }>;
}

interface RunList {
  workflow_runs: Array<{ status: string }>;
}

const isArtifactList = shape<ArtifactList>({
  artifacts: listOf(shape<ArtifactList["artifacts"][number]>({ id: isNumber, expired: isBoolean, workflow_run: optional(shape<{ id: number }>({ id: isNumber })) })),
});
const isRunList = shape<RunList>({ workflow_runs: listOf(shape<RunList["workflow_runs"][number]>({ status: isString })) });

async function absence(api: GhApi, slug: string, sha: string): Promise<CiResults> {
  const answer = (await api(`repos/${slug}/actions/runs?head_sha=${sha}&per_page=50`)).toString();
  const runs = decodeJson(answer, isRunList, "the run list");
  if (runs.workflow_runs.length === 0) return outcome("no-artifact", "no CI run for this commit");
  const unfinished = runs.workflow_runs.some((run) => run.status !== "completed");
  return unfinished ? outcome("not-finished", "CI not finished for this commit") : outcome("no-artifact", "CI finished and uploaded no results artifact");
}

async function fromArtifact(api: GhApi, slug: string, artifact: ArtifactList["artifacts"][number]): Promise<CiResults> {
  const runUrl = artifact.workflow_run === undefined ? null : `https://github.com/${slug}/actions/runs/${artifact.workflow_run.id}`;
  const file = readZip(await api(`repos/${slug}/actions/artifacts/${artifact.id}/zip`)).get(RESULTS_FILE);
  if (file === undefined) return outcome("unreadable", `the artifact holds no ${RESULTS_FILE}`, runUrl);
  try {
    const results = parseResults(file.toString());
    return outcome("ok", `${results.gates.length} gates measured in CI (library ${results.library})`, runUrl, results);
  } catch (error) {
    return outcome("unreadable", `${RESULTS_FILE}: ${messageOf(error)}`, runUrl);
  }
}

export function ghCi(api: GhApi): CiSource {
  return {
    async results(project, remoteUrl, sha) {
      const slug = ownerAndName(project, remoteUrl);
      if (slug === null) return outcome("unsupported", `CI source unsupported for remote ${remoteUrl ?? "(none)"}`);
      try {
        const name = encodeURIComponent(project.ciArtifact.replace("{sha}", sha));
        const answer = (await api(`repos/${slug}/actions/artifacts?name=${name}&per_page=5`)).toString();
        const listed = decodeJson(answer, isArtifactList, "the artifact list");
        const usable = listed.artifacts.find((artifact) => !artifact.expired);
        return usable === undefined ? await absence(api, slug, sha) : await fromArtifact(api, slug, usable);
      } catch (error) {
        return outcome("unavailable", `gh: ${messageOf(error)}`);
      }
    },
  };
}

const MAX_ARTIFACT_BYTES = 256 * 1024 * 1024;

export const runGh: GhApi = (path) =>
  new Promise((resolve, reject) => {
    execFile("gh", ["api", path], { encoding: "buffer", maxBuffer: MAX_ARTIFACT_BYTES }, (error, stdout, stderr) =>
      error ? reject(new Error(stderr.toString().trim() || error.message)) : resolve(stdout),
    );
  });
