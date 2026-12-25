"""A real sbt lint compile of the scala-warnings fixture in a scratch copy, for the tests of the export plugin (sbt/RatchetsExport.scala):
the plugin runs only inside a build, so its tests drive one."""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from typing import Callable, List

CLEAN = "src/main/scala/demo/Clean.scala"
FIXTURE_TO_LIBRARY = os.path.join("..", "..", "..", "..", "sbt")
PLUGIN_PATH = 'baseDirectory.value / ".." / ".." / ".." / ".." / ".." / ".." / "sbt"'
WARNINGS = os.path.join("target", "ratchets", "root.lint.warnings.tsv")


def available() -> bool:
    return shutil.which("sbt") is not None


def clean_source(result_type: str, value: str) -> str:
    """Clean's result type is inferred by Demo and Demo's by Clean: changing it recompiles each after the other."""
    return (f"package demo\n\nobject Clean {{\n  def one: {result_type} = {value}\n  def two = Demo.useClean\n"
            "  def bad: String = null\n}\n")


def rewrite(path: str, change: Callable[[str], str]) -> None:
    with open(path, encoding="utf-8") as handle:
        text = handle.read()
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(change(text))


def write(path: str, text: str) -> None:
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)


def lint(project: str) -> str:
    """`Lint/compile; Lint/ratchetsWarnings` in `project`: the warnings file it wrote."""
    done = subprocess.run(["sbt", "--server", "--batch", "Lint/compile; Lint/ratchetsWarnings"], cwd=project, text=True,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=900, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stdout[-2000:])
    with open(os.path.join(project, WARNINGS), encoding="utf-8") as handle:
        return handle.read()


def warning_rows_after_two_cycle_edit(fixtures: str, demo: str) -> List[str]:
    """Clean's warning rows after a compile, then an edit of Clean's result type, then the incremental compile."""
    library = os.path.normpath(os.path.join(fixtures, FIXTURE_TO_LIBRARY))
    with tempfile.TemporaryDirectory() as scratch:
        project = os.path.join(scratch, "project")
        shutil.copytree(os.path.join(fixtures, "project"), project)
        rewrite(os.path.join(project, "project", "plugins.sbt"), lambda text: text.replace(PLUGIN_PATH, f'file("{library}")'))
        rewrite(os.path.join(project, demo), lambda text: text.replace("object Demo {", "object Demo {\n  def useClean = Clean.one", 1))
        write(os.path.join(project, CLEAN), clean_source("Int", "7"))
        lint(project)
        write(os.path.join(project, CLEAN), clean_source("Long", "8L"))
        return [line for line in lint(project).splitlines() if line.startswith("warning\t" + CLEAN)]
