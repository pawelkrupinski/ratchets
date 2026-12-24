"""The reports the real tools wrote (fixtures/reports: sbt-scoverage, coverage.py, stryker4s over tiny projects), with the root of the
project they ran in written `@ROOT@`: the report gates' and readers' tests put their own root in."""
from __future__ import annotations

import os

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "reports")


def fixture(name: str, root: str) -> str:
    """The report `name` as the tool wrote it in a project rooted at `root`."""
    with open(os.path.join(FIXTURES, name), encoding="utf-8") as handle:
        return handle.read().replace("@ROOT@", root)


def older(path: str) -> None:
    """The file at `path` made the oldest of its directory's (modified in 1970)."""
    os.utime(path, (1, 1))
