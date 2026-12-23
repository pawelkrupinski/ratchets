"""Scratch git repositories for the tests: git run with no user or system config, a fixed identity, no signing and no
background maintenance, so a case sees only the repository it made."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from typing import Dict, Mapping, Optional, Tuple

from ratchets import config, tool_git
from ratchets.checkout import Checkout
from ratchets.seams.tool_files import Files, LocalDisk

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # this library's checkout
DROPPED_PREFIXES = ("GIT_", "GITHUB_", "RUNNER_")
ISOLATED = {
    "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_COUNT": "8",
    "GIT_CONFIG_KEY_0": "user.name", "GIT_CONFIG_VALUE_0": "Spec",
    "GIT_CONFIG_KEY_1": "user.email", "GIT_CONFIG_VALUE_1": "spec@example.test",
    "GIT_CONFIG_KEY_2": "commit.gpgsign", "GIT_CONFIG_VALUE_2": "false",
    "GIT_CONFIG_KEY_3": "tag.gpgsign", "GIT_CONFIG_VALUE_3": "false",
    "GIT_CONFIG_KEY_4": "init.defaultBranch", "GIT_CONFIG_VALUE_4": "main",
    "GIT_CONFIG_KEY_5": "safe.directory", "GIT_CONFIG_VALUE_5": "*",
    "GIT_CONFIG_KEY_6": "maintenance.auto", "GIT_CONFIG_VALUE_6": "false",
    "GIT_CONFIG_KEY_7": "gc.auto", "GIT_CONFIG_VALUE_7": "0",
    "PYTHONDONTWRITEBYTECODE": "1",
}


def isolated_env(base: Mapping[str, str], extra: Optional[Mapping[str, Optional[str]]] = None) -> Dict[str, str]:
    """`base` without the run's git, CI and runner variables, plus the isolation, plus `extra` (a None value unsets)."""
    env = {k: v for k, v in base.items() if not k.startswith(DROPPED_PREFIXES)}
    env.update(ISOLATED)
    for key, value in (extra or {}).items():
        if value is None:
            env.pop(key, None)
        else:
            env[key] = value
    return env


def scratch_git(repo: str, *args: str, extra: Optional[Mapping[str, Optional[str]]] = None) -> str:
    """git in a scratch repository, isolated, its stdout stripped. Refuses a path inside this checkout."""
    if (os.path.realpath(repo) + os.sep).startswith(ROOT + os.sep):
        raise AssertionError(f"refusing {repo}: it is inside this checkout, not a scratch repository")
    done = subprocess.run(["git", "-C", repo, *args], env=isolated_env(os.environ, extra), check=True,
                          capture_output=True, text=True)
    return done.stdout.strip()


def scratch_repo(repo: str, *init_args: str) -> str:
    """`repo` made and a scratch repository initialised in it; its path."""
    os.makedirs(repo, exist_ok=True)
    scratch_git(repo, "init", "-q", *init_args)
    return repo


def commit_all(repo: str, message: str) -> str:
    """Every change in the scratch repository committed: the commit's sha."""
    scratch_git(repo, "add", "-A")
    scratch_git(repo, "commit", "-q", "-m", message)
    return scratch_git(repo, "rev-parse", "HEAD")


def commit_files(repo: str, files: Mapping[str, Optional[str]], message: str) -> str:
    """Each `path: text` written under the repository (a None text removes the file), then every change committed."""
    for path, text in files.items():
        full = os.path.join(repo, path)
        if text is None:
            os.remove(full)
        else:
            os.makedirs(os.path.dirname(full) or ".", exist_ok=True)
            with open(full, "w", encoding="utf-8") as f:
                f.write(text)
    return commit_all(repo, message)


class ScratchRepositoryCase(unittest.TestCase):
    """A case over one scratch repository, `self.repo`, with no GIT_* variable of the run in this process's
    environment while it runs (a module imported in-process reads os.environ) and the working directory restored after it
    (a gate run with --root enters the checkout). `write` puts a file in the repository."""

    def setUp(self) -> None:
        old_cwd = os.getcwd()
        self.addCleanup(os.chdir, old_cwd)
        saved = {k: os.environ.pop(k) for k in list(os.environ) if k.startswith("GIT_")}
        self.addCleanup(os.environ.update, saved)
        self.dir = tempfile.mkdtemp(prefix="ratchets-test-")
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.repo = scratch_repo(os.path.join(self.dir, "repo"))

    def commit(self, files: Mapping[str, Optional[str]], message: str) -> str:
        return commit_files(self.repo, files, message)

    def write(self, relative: str, text: str) -> None:
        path = os.path.join(self.repo, relative)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)

    def run_python(self, *argv: str) -> "subprocess.CompletedProcess[str]":
        """`python3 -B <argv>` from the scratch repository with the library importable, no git config reaching it."""
        env = isolated_env(os.environ, {"PYTHONPATH": os.path.join(ROOT, "python")})
        return subprocess.run([sys.executable, "-B", *argv], cwd=self.repo, env=env, capture_output=True, text=True)

    def run_module(self, module: str, *argv: str) -> Tuple[int, str]:
        """`python3 -m ratchets.<module> <argv>` from the scratch repository: its exit code and what it printed."""
        done = self.run_python("-m", f"ratchets.{module}", *argv)
        return done.returncode, done.stdout + done.stderr

    def text(self, relative: str) -> str:
        """A file of the scratch repository, as text."""
        with open(os.path.join(self.repo, relative), encoding="utf-8") as handle:
            return handle.read()


def real_files(root: str) -> Files:
    """The real disk, paths taken against `root`."""
    return Files(LocalDisk(), root)


def real_checkout(root: str, registry: Optional[config.Config] = None) -> Checkout:
    """The checkout at `root` as a tool's entry point builds it: the real disk and the real git."""
    return Checkout(real_files(root), tool_git.SubprocessGitRepo(tool_git.Git.here(root)), registry or config.Config())


def entered_checkout(root: str) -> Tuple[Files, tool_git.Git, Checkout]:
    """The working directory moved into `root` as a gate run with --root does, then the real disk, the real git and the
    checkout with the registry `root` holds."""
    os.chdir(root)
    files, git = Files.here(), tool_git.Git.here(root)
    return files, git, Checkout(files, tool_git.SubprocessGitRepo(git), config.load(files, root, {}))
