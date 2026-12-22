"""bin/ratchets-bump (bump_cli, bump_run, bump_plan, bump_table, release_tags): the release resolved from `git ls-remote --tags` (the
highest vX.Y.Z, non-release tags ignored), the scan that no repository pinning the library lacks a row, the library's CI gate, and
each consumer's move, over a recording runner standing at the one boundary. One test per refusal. Names are placeholders."""
import json
import unittest
from typing import Any, Dict, List, Optional, Sequence, Tuple

from ratchets import bump_cli, bump_plan, bump_table
from ratchets.bump_host import RunnerHost
from ratchets.release_tags import judge_ci, latest_release, release_commits, tag_of_commit
from ratchets.seams.tool_files import Files
from ratchets.tool_process import Captured, Command, RecordingRunner


def sha(number: int) -> str:
    return f"{number:040x}"


# A real-shaped `git ls-remote --tags`: an annotated tag has a second, peeled `^{}` row (the commit); some tags are no release.
LS_REMOTE = "\n".join([
    f"{sha(1)}\trefs/tags/v0.9.9", f"{sha(0xa0)}\trefs/tags/v0.10.0", f"{sha(2)}\trefs/tags/v0.10.0^{{}}",
    f"{sha(3)}\trefs/tags/v1.0", f"{sha(4)}\trefs/tags/v2.0.0-rc1", f"{sha(5)}\trefs/tags/nightly", f"{sha(6)}\trefs/tags/v0.8.1",
])
GREEN = [{"workflowName": "ci", "status": "completed", "conclusion": "success", "createdAt": "2026-12-20T10:00:00Z"}]
TABLE = "\n".join([
    "*\troot\t/work",
    "service-a\trepo\t/work/service-a", "service-a\tpin\tsubmodule vendor/ratchets", "service-a\tworktree\tcommand make-tree {tag}",
    "service-a\tbefore\tmeasure before", "service-a\tparity\tcompare rows", "service-a\tcheck\trun gates", "service-a\tland\tpush it",
    "service-b\trepo\t/work/service-b", "service-b\tpin\tcommand sync-tree {tag} {library}", "service-b\tcurrent\tprint-pin",
    "service-b\tpaths\tvendor/ratchets", "service-b\tworktree\tplain /work/trees", "service-b\tparity\tcompare rows",
    "service-b\tcheck\trun gates", "service-b\ttrailer\tCo-Authored-By: A Person <a@example.invalid>", "service-b\tland\tpush it",
])


class TagTest(unittest.TestCase):
    def test_the_latest_is_the_highest_semantic_version_and_non_release_tags_are_ignored(self):
        commits = release_commits(LS_REMOTE)
        self.assertEqual(sorted(commits), ["v0.10.0", "v0.8.1", "v0.9.9"], "v1.0, v2.0.0-rc1 and nightly are no release")
        self.assertEqual(latest_release(commits), "v0.10.0", "v0.10.0 beats v0.9.9: not a string comparison")

    def test_an_annotated_tag_names_its_peeled_commit(self):
        commits = release_commits(LS_REMOTE)
        self.assertEqual(commits["v0.10.0"], sha(2), "the `^{}` row, not the tag object")
        self.assertEqual(tag_of_commit(commits, sha(2)), "v0.10.0")
        self.assertIsNone(tag_of_commit(commits, sha(0xa0)))

    def test_no_release_among_the_tags_is_none_not_a_guess(self):
        self.assertIsNone(latest_release(release_commits(f"{sha(3)}\trefs/tags/v1.0\n{sha(5)}\trefs/tags/nightly")))

    def test_an_unknown_requested_tag_is_refused_and_none_means_latest(self):
        commits = release_commits(LS_REMOTE)
        self.assertIsNone(bump_cli.resolve_tag("v9.9.9", commits)[0])
        self.assertEqual(bump_cli.resolve_tag("v0.9.9", commits)[0], "v0.9.9")
        tag, said = bump_cli.resolve_tag(None, commits)
        self.assertEqual((tag, "v0.10.0" in said), ("v0.10.0", True))

    def test_ci_is_green_only_when_every_workflow_is_and_there_is_a_run(self):
        self.assertEqual(judge_ci(GREEN)[0], "green")
        self.assertEqual(judge_ci([])[0], "missing")
        self.assertEqual(judge_ci([{**GREEN[0], "conclusion": "failure"}])[0], "red")
        self.assertEqual(judge_ci([{**GREEN[0], "status": "in_progress", "conclusion": ""}])[0], "pending")
        rerun = [{**GREEN[0], "conclusion": "failure", "createdAt": "2026-12-20T09:00:00Z"}, GREEN[0]]
        self.assertEqual(judge_ci(rerun)[0], "green", "the newest run of a workflow decides it")

    def test_a_commit_green_on_one_ref_is_not_made_red_by_a_newer_run_of_another_ref(self):
        main = {**GREEN[0], "headBranch": "main"}
        tag_flake = {**GREEN[0], "headBranch": "v1.0", "conclusion": "failure", "createdAt": "2026-12-20T10:01:00Z"}
        self.assertEqual(judge_ci([main, tag_flake])[0], "green", "same commit, same code: a tag run's infrastructure flake is not a verdict on it")
        self.assertEqual(judge_ci([{**main, "conclusion": "failure"}, tag_flake])[0], "red", "red on every ref stays red")
        tag_rerun = {**tag_flake, "createdAt": "2026-12-20T10:02:00Z", "status": "in_progress", "conclusion": ""}
        self.assertEqual(judge_ci([{**main, "conclusion": "failure"}, tag_flake, tag_rerun])[0], "pending", "a rerun in flight is pending")


class TableTest(unittest.TestCase):
    def test_the_table_reads_both_pin_kinds(self):
        table = bump_table.parse_table(TABLE, "/home/me")
        self.assertEqual(table.roots, ("/work",))
        first, second = table.consumers
        self.assertEqual((first.pin_kind, first.paths, first.before), ("submodule", ("vendor/ratchets",), ("measure before",)))
        self.assertEqual((second.pin_kind, second.current, second.worktree_kind), ("command", "print-pin", "plain"))
        self.assertEqual(second.subject, bump_table.DEFAULT_SUBJECT)

    def test_a_home_is_expanded(self):
        table = bump_table.parse_table(TABLE.replace("/work/service-a", "~/service-a"), "/home/me")
        self.assertEqual(table.consumers[0].repo, "/home/me/service-a")

    def test_a_table_that_cannot_be_used_is_refused(self):
        bad = {
            "a row that is no three cells": "*\troot\t/w\nservice-a\trepo",
            "an unknown key": TABLE + "\nservice-a\tfrobnicate\tx",
            "no root": "\n".join(line for line in TABLE.splitlines() if "root" not in line),
            "no parity": "\n".join(line for line in TABLE.splitlines() if not line.startswith("service-b\tparity")),
            "a command pin with no current": "\n".join(line for line in TABLE.splitlines() if "print-pin" not in line),
            "a key given twice": TABLE + "\nservice-a\trepo\t/elsewhere",
            "no consumer": "*\troot\t/w",
        }
        for why, text in bad.items():
            with self.subTest(why):
                with self.assertRaises(ValueError):
                    bump_table.parse_table(text, "/h")

    def test_the_example_table_is_one_the_tool_reads(self):
        with open("consumers/ratchets-bump.example.tsv", encoding="utf-8") as example:
            table = bump_table.parse_table(example.read(), "/home/me")
        self.assertEqual([consumer.name for consumer in table.consumers], ["alpha", "beta"])


class PinTest(unittest.TestCase):
    def setUp(self):
        self.submodule, self.vendored = bump_table.parse_table(TABLE, "/h").consumers

    def test_a_gitlink_is_named_by_its_tag_else_its_short_commit(self):
        commits = release_commits(LS_REMOTE)
        self.assertEqual(bump_plan.current_pin(self.submodule, f"160000 commit {sha(2)}\tvendor/ratchets", commits), "v0.10.0")
        self.assertEqual(bump_plan.current_pin(self.submodule, f"160000 commit {sha(0x77)}\tvendor/ratchets", commits), sha(0x77)[:8])
        self.assertIsNone(bump_plan.current_pin(self.submodule, "", commits))

    def test_a_command_pin_is_the_last_line_it_printed(self):
        self.assertEqual(bump_plan.current_pin(self.vendored, "warning\nv0.6.2\n", {}), "v0.6.2")
        self.assertIsNone(bump_plan.current_pin(self.vendored, "\n", {}))

    def test_a_scan_that_finds_nothing_is_a_problem_even_with_no_rows(self):
        self.assertEqual(1, len(bump_plan.coverage_problems([], [])))
        self.assertEqual([], bump_plan.coverage_problems(["/work/a"], ["/work/a"]))

    def test_what_pins_the_library(self):
        self.assertTrue(bump_plan.pins_library("a\nvendor/ratchets\n", "", "owner/lib"))
        self.assertTrue(bump_plan.pins_library("a\nvendor/ratchets/VENDORED.tsv\n", "", "owner/lib"))
        self.assertTrue(bump_plan.pins_library("a\ntools/VENDORED.tsv\n", "", "owner/lib"))
        self.assertTrue(bump_plan.pins_library("a\n", "[submodule \"x\"]\n url = https://host/owner/lib\n", "owner/lib"))
        self.assertFalse(bump_plan.pins_library("a\nvendor/other/file\n", "[submodule \"x\"]\n url = https://host/o/other\n", "owner/lib"))


class FakeRunner(RecordingRunner):
    """The boundary: answers by what the command is. `pins` maps a consumer's repository to what its pin read prints; `fail` maps
    a fragment of a command's text to the (code, output) it answers; `pinning` the repositories the scan finds pinning the library."""

    def __init__(self, ci: Any = None, pins: Optional[Dict[str, str]] = None, fail: Optional[Dict[str, Tuple[int, str]]] = None,
                 pinning: Sequence[str] = ("/work/service-a", "/work/service-b"), ls_remote: Optional[str] = LS_REMOTE):
        super().__init__()
        self.ci, self.pins, self.fail, self.pinning, self.ls_remote = (GREEN if ci is None else ci), pins or {}, fail or {}, pinning, ls_remote
        self.messages: List[str] = []

    def captured(self, command: Command) -> Captured:
        text = " ".join(command.argv)
        if command.input is not None:
            self.messages.append(str(command.input))
        for fragment, (code, output) in self.fail.items():
            if fragment in text:
                return Captured(code, output, "")
        return self.answer(command, text)

    def answer(self, command: Command, text: str) -> Captured:
        if command.argv[:2] == ["git", "ls-remote"]:
            return Captured(0 if self.ls_remote is not None else 128, self.ls_remote or "", "")
        if command.argv[:3] == ["gh", "run", "list"]:
            return Captured(1, "", "HTTP 502") if self.ci == "unreadable" else Captured(0, json.dumps(self.ci), "")
        if command.argv[:2] == ["git", "-C"]:
            return self.answer_scan(command, text)
        return self.answer_checkout(command, text)

    def answer_scan(self, command: Command, text: str) -> Captured:
        """The scan of a workspace repository for what it pins."""
        if "ls-tree" in text:
            return Captured(0, "vendor/ratchets\n" if command.argv[2] in self.pinning else "README\n", "")
        return Captured(1, "", "")

    def answer_checkout(self, command: Command, text: str) -> Captured:
        if "git fetch --quiet origin && " in text:
            return Captured(0, self.pins.get(command.cwd or "", ""), "")
        if "worktree add" in text or "make-tree" in text:
            return Captured(0, f"noise\n/trees/{(command.cwd or '').rsplit('/', 1)[-1]}-tree\n", "")
        if command.argv[:2] == ["git", "rev-parse"]:
            return Captured(0, "abc1234\n", "")
        return Captured(0, "", "")

    def timeouts_of(self, fragment: str) -> List[Optional[float]]:
        return [command.timeout for command in self.commands if fragment in " ".join(command.argv)]

    def ran_text(self, fragment: str) -> List[str]:
        return [" ".join(command.argv) for command in self.commands if fragment in " ".join(command.argv)]


def workspace() -> Files:
    files = Files.in_memory()
    for name in ("service-a", "service-b", "unrelated"):
        files.make_directories(files.path("/work", name, ".git"))
    files.make_directories(files.path("/work", "a-worktree"))
    files.write_text(files.path("/work", "a-worktree", ".git"), "gitdir: elsewhere")
    return files


def at(old: str, **kwargs: Any) -> FakeRunner:
    commits = release_commits(LS_REMOTE)
    kwargs["fail"] = {"hostname": (0, "laptop\n"), **kwargs.get("fail", {})}  # this process runs on `laptop`
    return FakeRunner(pins={"/work/service-a": f"160000 commit {commits[old]}\tvendor/ratchets", "/work/service-b": f"{old}\n"}, **kwargs)


def host_of(runner: FakeRunner, files: Optional[Files] = None) -> RunnerHost:
    return RunnerHost(runner, files or workspace(), {"PATH": "/bin"}, 4242)


def bump(runner: FakeRunner, tag: Optional[str] = "v0.10.0", only: Sequence[str] = (), land: bool = False, table_text: str = TABLE,
         files: Optional[Files] = None, owner: str = ""):
    said: List[str] = []
    code = bump_cli.bump_all(host_of(runner, files), bump_table.parse_table(table_text, "/h"), tag, only, land, now=lambda: 1000.0,
                             say=said.append, library_url="https://example.invalid/lib", runs_root="/runs", owner=owner)
    return code, "\n".join(said)


class RefusalTest(unittest.TestCase):
    def assert_nothing_touched(self, runner: FakeRunner) -> None:
        self.assertEqual(runner.ran_text("worktree add"), [])
        self.assertEqual(runner.ran_text("make-tree"), [])
        self.assertEqual(runner.ran_text("compare rows"), [])

    def test_a_tag_that_is_not_a_release_is_refused(self):
        runner = at("v0.8.1")
        code, said = bump(runner, "v9.9.9")
        self.assertEqual((code, "not a release tag" in said), (1, True))
        self.assert_nothing_touched(runner)

    def test_red_ci_missing_ci_and_unfinished_ci_refuse(self):
        for why, runs, word in (("red", [{**GREEN[0], "conclusion": "failure"}], "red"), ("missing", [], "missing"),
                                ("pending", [{**GREEN[0], "status": "in_progress", "conclusion": ""}], "pending")):
            with self.subTest(why):
                runner = at("v0.8.1", ci=runs)
                code, said = bump(runner)
                self.assertEqual((code, word in said), (1, True))
                self.assert_nothing_touched(runner)

    def test_ci_that_cannot_be_read_is_could_not_tell_not_a_refusal(self):
        runner = at("v0.8.1", ci="unreadable")
        code, said = bump(runner)
        self.assertEqual((code, "could not tell" in said), (2, True))
        self.assert_nothing_touched(runner)

    def test_tags_that_cannot_be_listed_are_could_not_tell(self):
        runner = at("v0.8.1", ls_remote=None)
        self.assertEqual(bump(runner)[0], 2)
        self.assert_nothing_touched(runner)

    def test_a_repository_pinning_the_library_with_no_row_refuses_everything(self):
        runner = at("v0.8.1", pinning=("/work/service-a", "/work/service-b", "/work/unrelated"))
        code, said = bump(runner)
        self.assertEqual((code, "/work/unrelated pins the library but has no row" in said), (2, True))
        self.assert_nothing_touched(runner)

    def test_a_row_the_scan_does_not_find_and_a_scan_that_finds_nothing_refuse(self):
        for pinning in (("/work/service-a",), ()):
            with self.subTest(pinning):
                runner = at("v0.8.1", pinning=pinning)
                self.assertEqual(bump(runner)[0], 2)
                self.assert_nothing_touched(runner)

    def test_a_worktree_is_not_a_checkout_the_scan_reports(self):
        runner = at("v0.8.1", pinning=("/work/service-a", "/work/service-b", "/work/unrelated", "/work/a-worktree"))
        found = bump_cli.pinning(host_of(runner), ["/work"])
        self.assertEqual(found, ["/work/service-a", "/work/service-b", "/work/unrelated"], "`.git` a file: a worktree, skipped")


class LatestTest(unittest.TestCase):
    def test_no_tag_takes_the_latest_prints_it_and_judges_its_ci(self):
        runner = at("v0.9.9")
        code, said = bump(runner, tag=None)
        self.assertEqual(code, 0, said)
        self.assertIn("latest release of pawelkrupinski/ratchets: v0.10.0", said)
        asked = [command for command in runner.commands if command.argv[:3] == ["gh", "run", "list"]]
        self.assertEqual(len(asked), 1)
        self.assertIn(sha(2), asked[0].argv, "the CI is asked for the peeled commit of the latest release")

    def test_an_explicit_tag_still_works(self):
        code, said = bump(at("v0.10.0"), tag="v0.9.9")
        self.assertEqual((code, "release v0.9.9" in said), (0, True))


class MoveTest(unittest.TestCase):
    def test_every_consumer_is_covered_by_default_and_the_scan_names_them(self):
        runner = at("v0.8.1")
        code, said = bump(runner)
        self.assertEqual(code, 0, said)
        self.assertIn("/work/service-a, /work/service-b", said)
        self.assertEqual(len(runner.messages), 2, "one commit per consumer")

    def test_a_consumer_already_at_the_tag_is_skipped(self):
        runner = at("v0.10.0")
        code, said = bump(runner)
        self.assertEqual((code, said.count("already at")), (0, 4))  # the pin and the result column, twice
        self.assertEqual(runner.ran_text("worktree add"), [])

    def test_a_clean_move_stops_at_the_commit_and_prints_the_land_command(self):
        runner = at("v0.8.1")
        code, said = bump(runner)
        self.assertEqual(code, 0, said)
        self.assertEqual(runner.ran_text("push it"), [], "no landing without --land")
        self.assertIn("committed abc1234; land: cd /trees/", said)
        self.assertIn("v0.8.1 -> v0.10.0", said)

    def test_the_submodule_is_staged_after_the_parity_and_a_command_pin_gets_a_library_clone(self):
        runner = at("v0.8.1")
        bump(runner)
        scripts = [" ".join(command.argv) for command in runner.commands if command.cwd == "/trees/service-a-tree"]
        order = [next(i for i, text in enumerate(scripts) if fragment in text) for fragment in ("measure before", "checkout --quiet v0.10.0",
                                                                                                   "compare rows", "git add vendor/ratchets")]
        self.assertEqual(order, sorted(order), "before, pin, parity, stage")
        self.assertTrue(runner.ran_text("git clone --quiet https://example.invalid/lib /runs/v0.10.0-1000/service-b/library"))
        self.assertTrue(runner.ran_text("sync-tree v0.10.0 /runs/v0.10.0-1000/service-b/library"))

    def test_commit_conventions_follow_each_consumers_rows(self):
        runner = at("v0.8.1")
        bump(runner)
        first, second = runner.messages
        self.assertEqual(first.splitlines()[0], "Bump the ratchets library to v0.10.0")
        self.assertNotIn("Co-Authored-By", first)
        self.assertTrue(second.rstrip().endswith("Co-Authored-By: A Person <a@example.invalid>"), "the trailer ends the message")

    def test_land_runs_each_consumers_own_rows_only_when_asked(self):
        runner = at("v0.8.1")
        code, said = bump(runner, land=True)
        self.assertEqual((code, said.count("landed abc1234")), (0, 2), said)
        self.assertEqual(len(runner.ran_text("push it")), 2)

    def test_parity_that_differs_stops_that_consumer_with_the_output(self):
        runner = at("v0.8.1", fail={"compare rows": (1, "< only before\n> only after\n")})
        code, said = bump(runner)
        self.assertEqual((code, "only before" in said), (1, True))
        self.assertEqual(runner.messages, [], "no commit where the parity differs")
        self.assertEqual(len(runner.ran_text("run gates")), 0, "no checks after a difference")

    def test_a_consumer_stopping_does_not_stop_the_other(self):
        runner = at("v0.8.1", fail={"measure before": (1, "sbt failed")})
        code, said = bump(runner)
        self.assertEqual(code, 1)
        self.assertEqual(len(runner.messages), 1)
        self.assertIn("worktree /trees/service-a-tree", said)

    def test_a_step_that_could_not_tell_is_exit_2(self):
        code, _ = bump(at("v0.8.1", fail={"compare rows": (2, "no contract")}), only=["service-b"])
        self.assertEqual(code, 2)

    def test_a_failing_check_stops_before_the_commit(self):
        runner = at("v0.8.1", fail={"run gates": (1, "a gate failed")})
        self.assertEqual(bump(runner)[0], 1)
        self.assertEqual(runner.messages, [])

    def test_a_consumer_past_its_deadline_stops(self):
        runner = at("v0.8.1")
        clock = iter([1000.0] + [1000.0 + 10 ** 6] * 60)
        said: List[str] = []
        code = bump_cli.bump_all(host_of(runner), bump_table.parse_table(TABLE, "/h"), "v0.10.0", ["service-b"], False,
                                 now=lambda: next(clock), say=said.append, library_url="u", runs_root="/runs")
        self.assertEqual((code, "deadline" in "\n".join(said)), (1, True))

    def test_a_step_may_run_past_an_hour_inside_the_consumers_timeout(self):
        runner = at("v0.8.1")
        bump(runner, only=["service-b"])
        self.assertEqual(runner.timeouts_of("compare rows"), [7200.0], "the bound is what is left of the default 7200 s, not 3600")

    def test_a_step_ended_by_its_bound_says_so_and_names_the_bound(self):
        code, said = bump(at("v0.8.1", fail={"compare rows": (124, "partial output")}), only=["service-b"])
        self.assertEqual(code, 1)
        self.assertIn("STEP timed out after 0 s (bound: the consumer's timeout, 7200 s left when it started)", said)

    def test_the_runs_folder_is_tmpdir_and_the_jvms_tmpdir(self):
        runner = at("v0.8.1")
        bump(runner, only=["service-b"])
        steps = [command for command in runner.commands if command.argv[:2] == ["bash", "-c"]]
        self.assertTrue(steps)
        for command in steps:
            self.assertEqual(command.env["TMPDIR"], "/runs/v0.10.0-1000/service-b/tmp")
            self.assertEqual(command.env["JAVA_TOOL_OPTIONS"], "-Djava.io.tmpdir=/runs/v0.10.0-1000/service-b/tmp")


HOLDER_TEXT = "pid=777\nhost=laptop\ntag=v0.9.9\nstart=500\nowner=other-session\n"
LOCK = "/runs/locks/service-b"


def locked(text: Optional[str] = HOLDER_TEXT) -> Files:
    files = workspace()
    files.make_directories(LOCK)
    if text is not None:
        files.write_text(f"{LOCK}/holder", text)
    return files


STAGE_TABLE = "\n".join([
    "*\troot\t/work",
    "service-a\trepo\t/work/service-a", "service-a\tpin\tsubmodule vendor/ratchets", "service-a\tworktree\tcommand make-tree {tag}",
    "service-a\texpected\tparity/expected.tsv",
    "service-a\tparity\tparity rows --expected {expected}",
    "service-a\tparity\tparity verdicts --count {sample} --expected {expected}",
    "service-a\tparity\tparity updates --expected {expected}",
    "service-a\tcheck\trun gates",
])


class StagesTest(unittest.TestCase):
    """The three parity stages all run, and what they find is reported together."""

    def stages(self, **fail: Tuple[int, str]) -> Tuple[int, str, FakeRunner]:
        runner = at("v0.8.1", fail=dict(fail), pinning=("/work/service-a",))
        code, said = bump(runner, only=["service-a"], table_text=STAGE_TABLE)
        return code, said, runner

    def test_failures_in_two_stages_are_both_reported_and_the_exit_is_non_zero(self):
        code, said, runner = self.stages(**{"parity rows": (1, "parity rows: UNEXPLAINED a.tsv: + x\n"),
                                            "parity updates": (1, "parity updates: UNEXPLAINED b.tsv: + y\n")})
        self.assertEqual(code, 1, said)
        self.assertIn("2 of 3 steps failed", said)
        self.assertIn("UNEXPLAINED a.tsv: + x", said)
        self.assertIn("UNEXPLAINED b.tsv: + y", said)
        self.assertEqual(len(runner.ran_text("parity verdicts")), 1, "the passing middle stage ran too")
        self.assertEqual(runner.messages, [], "no commit")
        self.assertEqual(runner.ran_text("run gates"), [], "no checks after a difference")

    def test_an_all_green_run_exits_0_and_commits(self):
        code, said, runner = self.stages()
        self.assertEqual((code, len(runner.messages)), (0, 1), said)
        self.assertEqual(len(runner.ran_text("parity ")), 3)

    def test_a_stage_that_cannot_run_is_exit_2_with_its_reason_and_the_others_still_report(self):
        code, said, _ = self.stages(**{"parity verdicts": (2, "parity verdicts: main has 0 landed ranges\n")})
        self.assertEqual(code, 2, said)
        self.assertIn("could not tell", said)
        self.assertIn("0 landed ranges", said)
        code, said, _ = self.stages(**{"parity verdicts": (2, "no judge\n"), "parity rows": (1, "UNEXPLAINED q\n")})
        self.assertEqual(code, 1, "a difference beats could-not-tell")
        self.assertIn("UNEXPLAINED q", said)
        self.assertIn("no judge", said)

    def test_expected_and_the_sample_reach_every_stage(self):
        _, _, runner = self.stages()
        for stage in ("parity rows", "parity verdicts", "parity updates"):
            self.assertIn("--expected parity/expected.tsv", runner.ran_text(stage)[0])
        self.assertIn("--count 10 ", runner.ran_text("parity verdicts")[0])

    def test_a_row_using_expected_with_no_expected_row_is_refused(self):
        with self.assertRaises(ValueError):
            bump_table.parse_table(STAGE_TABLE.replace("service-a\texpected\tparity/expected.tsv\n", ""), "/h")


class OwnerTest(unittest.TestCase):
    OWNED = TABLE + "\nservice-b\towner\tmovies-session"

    def test_the_owner_row_is_read_and_optional(self):
        first, second = bump_table.parse_table(self.OWNED, "/h").consumers
        self.assertEqual((first.owner, second.owner), ("", "movies-session"))

    def test_another_caller_is_refused_and_the_owner_is_named(self):
        runner = at("v0.8.1")
        for caller in ("", "coordination-session"):
            with self.subTest(caller):
                code, said = bump(runner, only=["service-b"], table_text=self.OWNED, owner=caller)
                self.assertEqual(code, 1)
                self.assertIn("owned by movies-session", said)
                self.assertEqual(runner.ran_text("worktree add"), [], "no worktree for a refused consumer")

    def test_the_owner_may_bump_and_the_owner_is_printed(self):
        code, said = bump(at("v0.8.1"), only=["service-b"], table_text=self.OWNED, owner="movies-session")
        self.assertEqual(code, 0)
        self.assertIn("service-b is owned by movies-session", said)

    def test_a_row_with_no_owner_takes_any_caller(self):
        self.assertEqual(bump(at("v0.8.1"), only=["service-a"], table_text=self.OWNED, owner="anyone")[0], 0)


class LockTest(unittest.TestCase):
    def test_a_live_lock_refuses_and_names_its_holder_and_is_left_alone(self):
        runner, files = at("v0.8.1"), locked()
        code, said = bump(runner, only=["service-b"], files=files)
        self.assertEqual(code, 1)
        self.assertIn("another bump of service-b is running (pid 777 on laptop, bumping to v0.9.9", said)
        self.assertIn("owner other-session", said)
        self.assertEqual(runner.ran_text("sync-tree"), [], "nothing moved")
        self.assertEqual(files.read_text(f"{LOCK}/holder"), HOLDER_TEXT, "the holder's lock is still its own")

    def test_a_holder_on_another_host_cannot_be_judged_dead_and_refuses(self):
        runner = at("v0.8.1", fail={"kill -0": (1, "")})
        code, said = bump(runner, only=["service-b"], files=locked(HOLDER_TEXT.replace("laptop", "elsewhere")))
        self.assertEqual((code, "another bump of service-b is running" in said), (1, True))

    def test_a_lock_with_no_holder_record_refuses(self):
        code, said = bump(at("v0.8.1"), only=["service-b"], files=locked(None))
        self.assertEqual((code, "no readable holder record" in said), (1, True))

    def test_a_dead_holders_lock_is_reported_and_taken_over(self):
        runner, files = at("v0.8.1", fail={"kill -0 777": (1, "no such process")}), locked()
        code, said = bump(runner, only=["service-b"], files=files)
        self.assertEqual(code, 0, said)
        self.assertIn("a dead process: taken over", said)
        self.assertTrue(runner.ran_text("sync-tree"))
        self.assertFalse(files.exists(LOCK), "released when the bump is over")

    def test_the_lock_names_the_bump_while_it_runs_and_is_released_after_a_clean_one(self):
        files, seen = workspace(), []
        runner = at("v0.8.1")
        original = runner.answer_checkout

        def watching(command: Command, text: str) -> Captured:
            if "sync-tree" in text:
                seen.append(files.read_text(f"{LOCK}/holder"))
            return original(command, text)

        runner.answer_checkout = watching  # type: ignore[method-assign]
        self.assertEqual(bump(runner, only=["service-b"], files=files, owner="me")[0], 0)
        self.assertEqual(seen, ["pid=4242\nhost=laptop\ntag=v0.10.0\nstart=1000\nowner=me\n"])
        self.assertFalse(files.exists(LOCK))

    def test_the_lock_is_released_when_the_bump_stops(self):
        for why, fail in (("parity differs", {"compare rows": (1, "differs")}), ("worktree not made", {"worktree add": (1, "no")})):
            with self.subTest(why):
                files = workspace()
                self.assertEqual(bump(at("v0.8.1", fail=fail), only=["service-b"], files=files)[0], 1)
                self.assertFalse(files.exists(LOCK))

    def test_a_consumer_already_at_the_tag_takes_no_lock(self):
        files = locked()
        self.assertEqual(bump(at("v0.10.0"), only=["service-b"], files=files)[0], 0)

    def test_a_crash_inside_the_bump_still_releases_the_lock(self):
        files, runner = workspace(), at("v0.8.1")

        original = runner.answer_checkout

        def crashing(command: Command, text: str) -> Captured:
            if "sync-tree" in text:
                raise RuntimeError("boom")
            return original(command, text)

        runner.answer_checkout = crashing  # type: ignore[method-assign]
        with self.assertRaises(RuntimeError):
            bump(runner, only=["service-b"], files=files)
        self.assertFalse(files.exists(LOCK))


if __name__ == "__main__":
    unittest.main()
