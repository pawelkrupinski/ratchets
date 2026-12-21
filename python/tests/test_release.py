"""bin/release (release_cli, release_gate): the tag is made only from origin/main's commit, with version.py and the changelog saying it and
that commit's CI completed success; every refusal, the unreadable answers and the success path over a recording runner standing at the
one boundary (no real git or gh; nothing is tagged)."""
import json
import unittest
from typing import Callable, List

from ratchets import release_cli, release_gate
from ratchets.bump_host import RunnerHost
from ratchets.seams.tool_files import Files
from ratchets.tool_process import Captured, Command, RecordingRunner

HEAD, OTHER = "a" * 40, "b" * 40
VERSION_PY = 'from __future__ import annotations\n\nVERSION = "0.27.0"\n'
README = "## Changelog\n### v0.27.0\n\n- one\n\n### v0.26.3\n\n- older\n"
GREEN = [{"workflowName": "ci", "status": "completed", "conclusion": "success", "headBranch": "main", "createdAt": "2026-12-21T10:00:00Z"}]


class World(RecordingRunner):
    """What git and gh answer; each field is one thing the test varies."""

    def __init__(self) -> None:
        super().__init__()
        self.head, self.origin_main, self.version_py, self.readme = HEAD, HEAD, VERSION_PY, README
        self.local_tags, self.remote_tags, self.runs, self.gh_code = "", "", GREEN, 0
        self.failing: Callable[[List[str]], bool] = lambda argv: False

    def captured(self, command: Command) -> Captured:
        return {"gh": self.gh_says, "git": self.git_says}[command.argv[0]](list(command.argv))

    def gh_says(self, argv: List[str]) -> Captured:
        return Captured(0, json.dumps(self.runs), "") if self.gh_code == 0 else Captured(self.gh_code, "", "no auth")

    def git_says(self, argv: List[str]) -> Captured:
        return Captured(128, "", "boom") if self.failing(argv) else Captured(0, self.git_text(argv[1], argv[2:]), "")

    def git_text(self, verb: str, rest: List[str]) -> str:
        shown = {"HEAD:python/ratchets/version.py": self.version_py, "HEAD:README.md": self.readme}
        return {"rev-parse": lambda: self.head if rest[0] == "HEAD" else self.origin_main, "ls-remote": lambda: self.remote_tags,
                "tag": lambda: self.local_tags if rest[0] == "--list" else "", "log": lambda: "v0.27.0: the title\n",
                "show": lambda: shown[rest[0]]}.get(verb, lambda: "")()

    def mutating(self) -> List[List[str]]:
        return [list(each.argv) for each in self.commands if each.argv[1] in ("tag", "push") and "--list" not in each.argv]


def run(world: World, tag: str = "v0.27.0"):
    said: List[str] = []
    code = release_cli.release(RunnerHost(world, Files.here(), {}, 1), "/repo", tag, said.append)
    return code, "\n".join(said)


class ReleaseTest(unittest.TestCase):
    def refused(self, world: World, fragment: str, tag: str = "v0.27.0") -> None:
        code, said = run(world, tag)
        self.assertEqual(1, code, said)
        self.assertIn(fragment, said)
        self.assertEqual([], world.mutating(), "a refused release tags and pushes nothing")

    def test_success_tags_annotated_with_the_commit_title_and_pushes_the_tag_only(self):
        world = World()
        code, said = run(world)
        self.assertEqual(0, code, said)
        self.assertEqual([["git", "tag", "-a", "v0.27.0", "-m", "v0.27.0: the title", "HEAD"], ["git", "push", "origin", "v0.27.0"]], world.mutating())

    def test_a_commit_that_is_not_origin_mains_is_refused(self):
        world = World()
        world.origin_main = OTHER
        self.refused(world, "is not origin/main")

    def test_a_version_file_behind_the_tag_is_refused(self):
        world = World()
        world.version_py = 'VERSION = "0.26.3"\n'
        self.refused(world, "version.py says 0.26.3, the tag is v0.27.0")

    def test_a_changelog_whose_newest_heading_is_not_the_tag_is_refused(self):
        world = World()
        world.readme = "## Changelog\n### v0.26.3\n\n- older\n"
        self.refused(world, "newest changelog heading is v0.26.3")

    def test_a_tag_that_is_no_release_is_refused(self):
        self.refused(World(), "is not a release tag", tag="v1.2")

    def test_an_existing_tag_local_or_remote_is_refused(self):
        local, remote = World(), World()
        local.local_tags, remote.remote_tags = "v0.27.0\n", f"{HEAD}\trefs/tags/v0.27.0\n"
        self.refused(local, "already exists")
        self.refused(remote, "already exists")

    def test_ci_not_green_is_refused_red_pending_and_missing(self):
        for runs, said in [([{**GREEN[0], "conclusion": "failure"}], "is red"), ([{**GREEN[0], "status": "in_progress", "conclusion": ""}], "is pending"),
                           ([], "is missing")]:
            world = World()
            world.runs = runs
            self.refused(world, said)

    def test_one_red_workflow_among_green_ones_is_red(self):
        world = World()
        world.runs = GREEN + [{**GREEN[0], "workflowName": "other", "conclusion": "failure"}]
        self.refused(world, "other (failure)")

    def test_every_reason_is_said_at_once(self):
        world = World()
        world.origin_main, world.version_py = OTHER, 'VERSION = "0.1.0"\n'
        code, said = run(world)
        self.assertEqual((1, 2), (code, said.count("release: refused:")))

    def test_unreadable_ci_or_git_is_could_not_tell_not_a_refusal(self):
        gh, git = World(), World()
        gh.gh_code = 1
        git.failing = lambda argv: argv[:2] == ["git", "fetch"]
        for world in (gh, git):
            code, said = run(world)
            self.assertEqual((2, True), (code, "could not tell" in said), said)
            self.assertEqual([], world.mutating())

    def test_check_tag_for_ci_passes_a_matching_tag_and_fails_a_hand_made_one(self):
        said: List[str] = []
        host = RunnerHost(World(), Files.here(), {}, 1)
        self.assertEqual(0, release_cli.check(host, "/repo", "v0.27.0", said.append))
        self.assertEqual(1, release_cli.check(host, "/repo", "v0.26.4", said.append))
        self.assertIn("tag v0.26.4 refused", said[-1])

    def test_check_tag_that_cannot_read_the_commit_is_could_not_tell(self):
        world = World()
        world.failing = lambda argv: argv[:2] == ["git", "show"]
        self.assertEqual(2, release_cli.check(RunnerHost(world, Files.here(), {}, 1), "/repo", "v0.27.0", lambda line: None))

    def test_the_pure_gate(self):
        self.assertEqual("0.27.0", release_gate.version_of_file(VERSION_PY))
        self.assertIsNone(release_gate.version_of_file("nothing"))
        self.assertEqual([], release_gate.tag_refusals("v0.27.0", VERSION_PY, README))
        self.assertEqual("v0.1.0", release_gate.tag_message("  ", "v0.1.0"))
