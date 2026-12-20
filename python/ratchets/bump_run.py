"""ONE REPOSITORY'S BUMP, run: worktree, the pin moved, the parity judged, the repository's checks, one commit, and with `land`
its landing. Every command goes through the injected `Runner` (a test hands a recording fake); every decision is bump_plan's.

A step's exit code is its verdict: 0 passed, 2 could not tell (the repository is `unread`, exit 2), anything else stops the
repository (`stopped`, exit 1) with the step's name and the tail of its output; a stopped repository's worktree is left for
inspection and named. The repository's whole bump is bounded by its `timeout`; each step by what is left of it."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Dict, List, Mapping, Optional, Sequence

from ratchets import bump_plan
from ratchets.bump_plan import COULD_NOT_TELL, Row, fill, tail
from ratchets.bump_table import Consumer
from ratchets.tool_process import Command, Runner

STEP_LIMIT = 3600  # seconds one step may take, within the repository's own bound


@dataclass(frozen=True)
class Failure:
    report: str
    code: int


class Bump:
    """One consumer's move to `tag`. `env` is the process's environment, read once by the caller; the run's folder holds the
    TMPDIR and the library clone."""

    def __init__(self, runner: Runner, env: Mapping[str, str], consumer: Consumer, tag: str, commits: Mapping[str, str], *,
                 run: str, library_url: str, deadline: float, now: Callable[[], float], land: bool,
                 say: Callable[[str], None]) -> None:
        self.runner, self.consumer, self.tag, self.commits, self.run, self.land = runner, consumer, tag, commits, run, land
        self.library_url, self.deadline, self.now, self.say = library_url, deadline, now, say
        scratch = f"{run}/tmp"
        self.env: Dict[str, str] = {**env, "TMPDIR": scratch, "JAVA_TOOL_OPTIONS": f"-Djava.io.tmpdir={scratch}"}
        self.tree = consumer.repo
        self.pin = "?"

    def go(self) -> Row:
        pin = self.read_pin()
        if isinstance(pin, Row):
            return pin
        self.pin = pin
        if pin == self.tag:
            return Row(self.consumer.name, "skipped", f"{pin} (already at)", result="already at")
        started = self.start()
        if started is not None:
            return started
        for steps, parity in ((self.consumer.before, "-"), (self.pin_steps(), "-"), (self.consumer.parity, "differs")):
            failed = self.steps(steps)
            if failed:
                return self.stopped(failed, parity)
        failed = self.steps([f"git add {' '.join(self.consumer.paths)}"] + list(self.consumer.check))
        return self.stopped(failed, "identical", "fails") if failed else self.commit_and_land()

    def command(self, script: str, cwd: str, seconds: float, text: Optional[str] = None) -> Command:
        script = fill(script, self.tag, self.run, self.tree)
        return Command(["bash", "-c", f"set -euo pipefail\n{script}"], self.env, cwd=cwd, timeout=seconds, input=text)

    def read_pin(self) -> "str | Row":
        done = self.runner.capture(self.command(bump_plan.read_pin_command(self.consumer), self.consumer.repo, 300))
        pin = bump_plan.current_pin(self.consumer, done.stdout, self.commits) if done.code == 0 else None
        return pin or Row(self.consumer.name, "unread", result=f"cannot read the pin (rc {done.code}): {tail(done.stdout + done.stderr, 3)}")

    def start(self) -> Optional[Row]:
        """The run folder and the worktree; None when both are made."""
        name = self.consumer.name
        made = self.runner.capture(Command(["mkdir", "-p", f"{self.run}/tmp"], self.env, timeout=60))
        if made.code != 0:
            return Row(name, "unread", self.pin, result=f"no run folder {self.run}: {tail(made.stderr, 3)}")
        done = self.runner.capture(self.command(bump_plan.worktree_script(self.consumer, self.tag), self.consumer.repo, 600))
        lines = done.stdout.strip().splitlines()
        if done.code != 0 or not lines:
            return Row(name, "stopped", self.pin, result=f"worktree not made (rc {done.code}): {tail(done.stdout + done.stderr, 5)}")
        self.tree = lines[-1].strip()
        self.say(f"{name}: worktree {self.tree}")
        return None

    def pin_steps(self) -> List[str]:
        """The library clone when a command asks for it, then the move itself."""
        move = bump_plan.pin_script(self.consumer)
        clone = f"git clone --quiet {self.library_url} {{library}}"
        return [clone, move] if "{library}" in move else [move]

    def steps(self, scripts: Sequence[str]) -> Optional[Failure]:
        """Each script in the worktree under the repository's deadline; the first failure, None when all passed."""
        for script in scripts:
            left = self.deadline - self.now()
            label = fill(script, self.tag, self.run, self.tree).splitlines()[0][:80]
            if left <= 0:
                return Failure(f"{label}: the repository's deadline passed", 124)
            self.say(f"{self.consumer.name}: {label}")
            done = self.runner.capture(self.command(script, self.tree, min(STEP_LIMIT, left)))
            if done.code != 0:
                return Failure(f"{label}: rc {done.code}\n{tail(done.stdout + done.stderr)}", done.code)
        return None

    def stopped(self, failure: Failure, parity: str, checks: str = "-") -> Row:
        """`unread` when the failing step itself answered `could not tell` (2), else `stopped`; the worktree is left."""
        self.say(f"{self.consumer.name}: STOPPED at {failure.report}\n  worktree left at {self.tree}")
        status = "unread" if failure.code == COULD_NOT_TELL else "stopped"
        return Row(self.consumer.name, status, f"{self.pin} -> {self.tag}", parity, checks,
                   f"{failure.report.splitlines()[0]} (worktree {self.tree})")

    def commit_and_land(self) -> Row:
        c = self.consumer
        pins = f"{self.pin} -> {self.tag}"
        message = bump_plan.commit_message(c, self.tag, self.pin)
        commit = Command(["git", "commit", "--quiet", "-F", "-", "--", *c.paths], self.env, cwd=self.tree, timeout=300, input=message)
        done = self.runner.capture(commit)
        if done.code != 0:
            return Row(c.name, "stopped", pins, "identical", "ok", f"commit refused: {tail(done.stdout + done.stderr, 5)} (worktree {self.tree})")
        sha = self.runner.capture(Command(["git", "rev-parse", "--short", "HEAD"], self.env, cwd=self.tree, timeout=60)).stdout.strip()
        if not self.land:
            return Row(c.name, "done", pins, "identical", "ok", f"committed {sha}; land: {bump_plan.land_hint(c, self.tree)}")
        failed = self.steps(c.land)
        if failed:
            return Row(c.name, "stopped", pins, "identical", "ok",
                       f"commit {sha}, landing stopped at {failed.report.splitlines()[0]} (worktree {self.tree})")
        return Row(c.name, "done", pins, "identical", "ok", f"landed {sha}")
