"""The node JS/TS report run for real over a scratch repository: the fixture repository made and the report script run, shared
by the report's measure tests (test_js_report_measures, test_js_scoped_report)."""
from __future__ import annotations

import json
import os
import pathlib
from typing import Dict, Mapping, Tuple

from ratchets import tool_process
from ratchets.js_tools import Toolchain
from scratch_git import commit_all, scratch_repo


def make_repo(work: str, files: Mapping[str, str]) -> str:
    """A scratch repository under `work` holding `files`, committed; its path."""
    repo = scratch_repo(os.path.join(work, "repo"))
    for name, text in files.items():
        os.makedirs(os.path.dirname(os.path.join(repo, name)), exist_ok=True)
        pathlib.Path(repo, name).write_text(text, encoding="utf-8")
    commit_all(repo, "files")
    return repo


def run_node_report(work: str, repo: str, limits: Mapping[str, float], *arguments: str) -> Tuple[int, str, Dict[str, str]]:
    """(the node exit status, its stderr, the files it wrote by name) of the report over `repo`, `arguments` after the standard ones."""
    toolchain = Toolchain.here()
    limits_file, out = os.path.join(work, "limits.json"), os.path.join(work, "out")
    pathlib.Path(limits_file).write_text(json.dumps(dict(limits)), encoding="utf-8")
    argv = ["node", toolchain.report_script(), "--root", repo, "--out", out, "--limits", limits_file, *arguments]
    done = toolchain.runner.capture(tool_process.Command(argv, toolchain.node_env(toolchain.ensure()), cwd=repo))
    written = {name: pathlib.Path(out, name).read_text(encoding="utf-8") for name in os.listdir(out)} if os.path.isdir(out) else {}
    return done.code, done.stderr, written
