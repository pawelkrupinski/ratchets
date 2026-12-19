"""RUNNING ONE RATCHET over measured rows: the rows written beside a `scanned` row (how many sources the measure read: the
vacuity floor's evidence) into a scratch file, and the baseline engine run over it."""
from __future__ import annotations

import argparse
import os
import sys
import tempfile
from typing import Callable, List, Tuple

from ratchets import baseline_ratchet
from ratchets import config
from ratchets import tool_git

SCANNED = "python-files"
Row = Tuple[str, str, float]


def current_text(rows: List[Row], scanned: int) -> str:
    return "".join(f"{k}\t{key}\t{baseline_ratchet.show(v)}\n" for k, key, v in rows + [("scanned", SCANNED, scanned)])


def judge(spec: baseline_ratchet.Spec, rows: List[Row], scanned: int, command: str, ranges: List[str]) -> int:
    """`check` or `update` of the spec over the measured rows: the engine's exit code (0 holds, 1 violation, 2 could not measure)."""
    with tempfile.TemporaryDirectory(prefix="ratchet-") as scratch:
        current = os.path.join(scratch, "current.tsv")
        with open(current, "w", encoding="utf-8") as handle:
            handle.write(current_text(rows, scanned))
        return baseline_ratchet.run(spec, command, current, ranges)


def main(name: str, doc: str, ratchet: Callable[[tool_git.Git, config.Config, str, List[str]], int], argv: List[str]) -> int:
    """The command line every gate shares: `check|update [--root DIR] [--range A..B]...`; exit 2 on an error."""
    parser = argparse.ArgumentParser(description=doc, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("check", "update"))
    parser.add_argument("--root", default=".")
    parser.add_argument("--range", action="append", default=[])
    args = parser.parse_args(argv)
    root = os.path.abspath(args.root)
    os.chdir(root)
    try:
        return ratchet(tool_git.Git.here(root), config.load(root), args.command, args.range)
    except (OSError, ValueError, RuntimeError, tool_git.Failed) as e:
        print(f"{name}: {e}", file=sys.stderr)
        return 2
