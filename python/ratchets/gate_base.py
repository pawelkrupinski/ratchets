"""THE GATE'S BASE: the commit CI judges a push from (its ratchets judge BASE..AFTER), printed on stdout.

    python3 -m ratchets.gate_base [--workflow FILE] --after SHA --branch NAME [--since SHA]

--workflow is the gating workflow's file name under .github/workflows; by default the registry's `gate-workflow`
setting (ratchets.tsv). The main branch and the ref a branch forks from are the `main-branch` / `main-ref` settings.

WHY. CI used to judge github.event.before..github.sha. Two quick pushes broke that: concurrency's cancel-in-progress
(and GitHub's one-pending-run-per-group rule, which cancels a queued run even without it) cancels the first push's run,
and the second run judges only its own commits, so the first push's commits never had their trailers checked
(RV-SMALL, 2026-11-23). An all-zero `before` (a new branch, a force push) judged an empty range on main. So the base is
not the previous push but the last commit THE GATE PASSED:

  1. --since SHA (workflow_dispatch input `since`, the recovery after a force push dropped every passed commit): it,
     when it is an ancestor of AFTER;
  2. the newest SUCCESSFUL run of the gating workflow on this branch (the GitHub API, newest first) whose head commit is an
     ancestor of AFTER and not AFTER itself; a run's success means everything up to its head passed;
  3. on a branch other than main with no such run: merge-base(origin/main, AFTER), the branch's own commits;
  4. otherwise (main, and no passed ancestor: a force push past every passed commit, or the first run) no base: exit 2,
     loudly. An empty range on main would judge nothing.

EXIT. 0 the base printed; 2 could not decide (no passed ancestor on main, the API unreadable, a bad argument).
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import urllib.parse
import urllib.request
from typing import Callable, Iterable, List, Optional

from ratchets import config

RUNS_PER_PAGE = 100  # the newest passed runs looked at; a passed ancestor further back than this fails loudly


class NoBase(Exception):
    """The gate cannot say which commit to judge from; the message says why and what to do."""


def git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], capture_output=True, text=True)


def resolved(rev: str) -> str:
    result = git("rev-parse", "--verify", "--quiet", f"{rev}^{{commit}}")
    if result.returncode != 0:
        raise NoBase(f"{rev} is not a commit in this checkout (fetch-depth 0 needed)")
    return result.stdout.strip()


def is_ancestor(candidate: str, after: str) -> bool:
    """Whether `candidate` is an ancestor of `after`; a commit this checkout lacks (force-pushed away) is not."""
    return git("merge-base", "--is-ancestor", candidate, after).returncode == 0


def gate_base(after: str, branch: str, passed_heads: Callable[[], Iterable[str]], since: Optional[str] = None,
              workflow: str = "the gating workflow", main: str = "main", main_ref: str = "origin/main") -> str:
    """The commit to judge AFTER from (the module's numbered rules). `passed_heads` yields the head commits of the
    gating workflow's successful runs on `branch`, newest first; it is asked only when `since` is not given."""
    after = resolved(after)
    if since:
        since = resolved(since)
        if not is_ancestor(since, after):
            raise NoBase(f"--since {since} is not an ancestor of {after}")
        return since
    for head in passed_heads():
        if head != after and is_ancestor(head, after):
            return head
    if branch != main:
        merge_base = git("merge-base", main_ref, after)
        if merge_base.returncode != 0:
            raise NoBase(f"no merge-base of {main_ref} and {after}: {merge_base.stderr.strip()}")
        return merge_base.stdout.strip()
    raise NoBase(
        f"no passed run of {workflow} on {main} is an ancestor of {after} (a force push past every passed commit, or"
        f" the first run): judging nothing would pass anything. Dispatch the workflow with `since` set to the last"
        f" commit you know passed."
    )


def github_passed_heads(repository: str, workflow: str, branch: str, token: str,
                        api: str = "https://api.github.com") -> List[str]:
    """Head commits of the successful runs of `workflow` on `branch`, newest first (one page of RUNS_PER_PAGE)."""
    url = (f"{api}/repos/{repository}/actions/workflows/{urllib.parse.quote(workflow)}/runs"
           f"?branch={urllib.parse.quote(branch)}&status=success&per_page={RUNS_PER_PAGE}")
    request = urllib.request.Request(url, headers={
        "Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28"})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            body = json.load(response)
    except Exception as error:  # noqa: BLE001 - every way of not reading the runs is the same answer: no base
        raise NoBase(f"could not read the passed runs of {workflow} on {branch}: {error}") from error
    runs = body.get("workflow_runs") if isinstance(body, dict) else None
    if not isinstance(runs, list):
        raise NoBase(f"the runs API answered without a workflow_runs list: {str(body)[:200]}")
    print(f"gate base: {len(runs)} passed runs of {workflow} on {branch} read (of {body.get('total_count')})",
          file=sys.stderr)
    heads = [run.get("head_sha") if isinstance(run, dict) else None for run in runs]
    if not all(isinstance(head, str) and head for head in heads):
        raise NoBase(f"a run of {workflow} on {branch} came back without a head_sha")
    return heads


def main(argv: List[str]) -> int:
    parser = argparse.ArgumentParser(description="the commit CI judges a push from")
    parser.add_argument("--workflow", default="")
    parser.add_argument("--after", required=True)
    parser.add_argument("--branch", required=True)
    parser.add_argument("--since", default="")
    args = parser.parse_args(argv)
    try:
        registry = config.load()
    except (OSError, ValueError) as error:
        print(f"gate base: could not read the registry: {error}", file=sys.stderr)
        return 2
    workflow = args.workflow or registry.setting("gate-workflow")
    if not workflow:
        print("gate base: no --workflow and no `setting gate-workflow` in the registry", file=sys.stderr)
        return 2

    def passed_heads() -> List[str]:
        token, repository = os.environ.get("GITHUB_TOKEN", ""), os.environ.get("GITHUB_REPOSITORY", "")
        if not token or not repository:
            raise NoBase("GITHUB_TOKEN and GITHUB_REPOSITORY are needed to read the passed runs")
        return github_passed_heads(repository, workflow, args.branch, token,
                                   os.environ.get("GITHUB_API_URL", "https://api.github.com"))

    try:
        base = gate_base(args.after, args.branch, passed_heads, args.since or None, workflow,
                         registry.setting("main-branch"), registry.setting("main-ref"))
    except NoBase as error:
        print(f"gate base: {error}", file=sys.stderr)
        return 2
    print(f"gate base: {base} (the last commit the gate passed, or the branch's fork point)", file=sys.stderr)
    print(base)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
