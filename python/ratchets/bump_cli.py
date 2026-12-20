"""BUMP EVERY REPOSITORY THAT PINS THIS LIBRARY to one release, in one command (python3 -m ratchets.bump_cli; bin/ratchets-bump):

  bin/ratchets-bump [TAG] [--consumers FILE] [--repo NAME ...] [--land] [--library-url URL]

TAG is a release tag `vX.Y.Z`; none means the LATEST release of the library's origin (the highest semantic version of its
`git ls-remote --tags`, a tag that is no release ignored; the chosen tag is printed). The consumers are the rows of a LOCAL table
(bump_table.py documents it; default ~/.config/ratchets/consumers.tsv): by default every row is bumped, `--repo` narrows it.

  1. the table's `root` directories are scanned for repositories pinning the library (a vendor/ratchets path, a VENDORED.tsv,
     a .gitmodules naming the library): one with no row, or a row the scan did not find, refuses everything (exit 2), so no
     consumer is silently left behind; a scan that finds nothing is refused alike;
  2. the tag must exist and the library's CI for its commit must be green (a red, missing or unfinished run refuses, exit 1;
     a CI that cannot be read is exit 2);
  3. per repository (two at once, each bounded): a worktree from origin/main, the pin moved, its parity steps (any
     difference stops that repository with the output), its checks, one commit; a repository already at the tag is skipped;
  4. only with --land are the commits landed, each by the repository's own `land` rows; without it the command prints each one.

Prints a summary table. Exit 0 all moved or already there, 1 a repository stopped or the tag was refused, 2 could not tell."""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Callable, List, Mapping, Optional, Sequence, Tuple

from ratchets import bump_plan, bump_table, release_tags
from ratchets.bump_plan import EXIT_STOPPED, EXIT_UNREAD, Row, tail
from ratchets.bump_run import Bump
from ratchets.bump_table import Table
from ratchets.seams.tool_files import Files
from ratchets.tool_process import Command, Runner, SubprocessRunner, environment

LIBRARY_SLUG = "pawelkrupinski/ratchets"
DEFAULT_TABLE = "~/.config/ratchets/consumers.tsv"
RUNS = "~/.cache/ratchets-bump"
WORKERS = 2  # repositories bumped at once


class Library:
    """The library as the bump reads it: its release tags and its CI, through the injected runner."""

    def __init__(self, runner: Runner, env: Mapping[str, str], url: str) -> None:
        self.runner, self.env, self.url = runner, env, url

    def releases(self) -> Mapping[str, str]:
        """{tag: commit}; ValueError when origin cannot be read or has no release."""
        done = self.runner.capture(Command(["git", "ls-remote", "--tags", self.url], self.env, timeout=120))
        found = release_tags.release_commits(done.stdout) if done.code == 0 else {}
        if not found:
            raise ValueError(f"cannot read the release tags of {self.url} (git ls-remote rc {done.code}): {tail(done.stdout + done.stderr, 3)}")
        return found

    def ci(self, commit: str) -> Tuple[str, str]:
        """release_tags.judge_ci of the runs for `commit`; ValueError when gh cannot answer."""
        command = Command(["gh", "run", "list", "-R", LIBRARY_SLUG, "--commit", commit, "--limit", "50", "--json",
                           "status,conclusion,workflowName,createdAt"], self.env, timeout=120)
        done = self.runner.capture(command)
        runs = self.parse_runs(done.stdout) if done.code == 0 else None
        if runs is None:
            raise ValueError(f"cannot read the CI runs of {LIBRARY_SLUG}@{commit[:8]} (gh rc {done.code}): {tail(done.stdout + done.stderr, 3)}")
        return release_tags.judge_ci(runs)

    @staticmethod
    def parse_runs(text: str) -> Optional[List[dict]]:
        try:
            runs = json.loads(text)
        except ValueError:
            return None
        return runs if isinstance(runs, list) else None


def resolve_tag(requested: Optional[str], commits: Mapping[str, str]) -> Tuple[Optional[str], str]:
    """(tag, message): the requested release, else the highest one; None when there is none to use."""
    if requested is None:
        latest = release_tags.latest_release(commits)
        return latest, f"latest release of {LIBRARY_SLUG}: {latest} ({commits[latest][:8]})" if latest else "no release tag"
    if requested in commits:
        return requested, f"release {requested} ({commits[requested][:8]})"
    return None, f"{requested} is not a release tag of {LIBRARY_SLUG}"


class Scan:
    """The repositories pinning the library below the table's roots, from what each one's origin/main holds."""

    def __init__(self, files: Files, runner: Runner, env: Mapping[str, str], library: str) -> None:
        self.files, self.runner, self.env, self.library = files, runner, env, library

    def checkouts(self, roots: Sequence[str]) -> List[str]:
        """Each root that is a checkout, and each directory directly below one (a worktree has a `.git` file, not a directory)."""
        found = []
        for root in roots:
            candidates = [root] + [self.files.path(root, name) for name in self.files.list(root)] if self.files.is_dir(root) else []
            found += [path for path in candidates if self.files.is_dir(self.files.path(path, ".git"))]
        return sorted(set(found))

    def pinning(self, roots: Sequence[str]) -> List[str]:
        return [path for path in self.checkouts(roots) if self.pins(path)]

    def pins(self, repo: str) -> bool:
        listing = self.runner.capture(Command(["git", "-C", repo, "ls-tree", "-r", "--name-only", "origin/main"], self.env, timeout=120))
        if listing.code != 0:
            return False  # no origin/main there: nothing pinned on it
        modules = self.runner.capture(Command(["git", "-C", repo, "show", "origin/main:.gitmodules"], self.env, timeout=60))
        return bump_plan.pins_library(listing.stdout, modules.stdout if modules.code == 0 else "", self.library)


def bump_all(table: Table, runner: Runner, files: Files, env: Mapping[str, str], requested: Optional[str], only: Sequence[str],
             land: bool, *, now: Callable[[], float], say: Callable[[str], None], library_url: str, runs_root: str) -> int:
    """The whole command. `now` is read once, at the start: the run's folder name and every deadline."""
    started = now()
    try:
        found = Scan(files, runner, env, LIBRARY_SLUG).pinning(table.roots)
        say(f"ratchets-bump: repositories pinning the library: {', '.join(found) or 'none'}")
        problems = bump_plan.coverage_problems(found, sorted(c.repo for c in table.consumers))
        if problems:
            raise ValueError("; ".join(problems))
        library = Library(runner, env, library_url)
        commits = library.releases()
        tag, said = resolve_tag(requested, commits)
        say(f"ratchets-bump: {said}")
        verdict, why = library.ci(commits[tag]) if tag else ("none", "")
    except (ValueError, OSError) as error:
        say(f"ratchets-bump: could not tell: {error}")
        return EXIT_UNREAD
    if tag is None:
        return EXIT_STOPPED
    say(f"ratchets-bump: CI of {tag} ({commits[tag][:8]}): {verdict}, {why}")
    if verdict != "green":
        return EXIT_STOPPED
    chosen = [c for c in table.consumers if not only or c.name in only]
    runs = f"{runs_root}/{tag}-{int(started)}"
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        rows = list(pool.map(lambda c: Bump(runner, env, c, tag, commits, run=f"{runs}/{c.name}", library_url=library_url,
                                            deadline=started + c.timeout, now=now, land=land, say=say).go(), chosen))
    say("\n".join(bump_plan.table(rows)))
    return bump_plan.exit_code(rows)


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="ratchets-bump", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("tag", nargs="?", metavar="TAG", help="a release tag vX.Y.Z; omitted: the latest release")
    ap.add_argument("--consumers", default=DEFAULT_TABLE, metavar="FILE", help=f"the consumer table (default {DEFAULT_TABLE})")
    ap.add_argument("--repo", action="append", default=[], metavar="NAME", help="only this consumer (repeatable)")
    ap.add_argument("--land", action="store_true", help="land each commit through the consumer's own `land` rows")
    ap.add_argument("--library-url", default=f"https://github.com/{LIBRARY_SLUG}", help="where the library's tags and clone come from")
    return ap


def main(argv: Sequence[str]) -> int:
    args = parser().parse_args(argv)
    env = environment()
    home, files = env.get("HOME", ""), Files.here()
    try:
        table = bump_table.parse_table(files.read_text(bump_table.expand(args.consumers, home)), home)
    except (OSError, ValueError) as error:
        print(f"ratchets-bump: could not read the consumer table {args.consumers}: {error}", file=sys.stderr)
        return EXIT_UNREAD
    unknown = [name for name in args.repo if name not in {c.name for c in table.consumers}]
    if unknown:
        print(f"ratchets-bump: no consumer named {', '.join(unknown)} in {args.consumers}", file=sys.stderr)
        return EXIT_UNREAD
    return bump_all(table, SubprocessRunner(), files, env, args.tag, args.repo, args.land, now=time.time,
                    say=lambda line: print(line, flush=True), library_url=args.library_url, runs_root=bump_table.expand(RUNS, home))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
