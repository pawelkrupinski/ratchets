"""gate_base: CI judges a push from the last commit the gate PASSED, never from github.event.before. A push whose
predecessor's run was cancelled is judged with the predecessor's commits; an all-zero `before` (new branch, force push)
never makes an empty range on main: a branch is judged from its fork point off the main ref, and main with no passed
ancestor fails loudly (exit 2). The runs are read from the API of the workflow named (or the registry's), successful
runs only, and an unreadable or malformed answer is no base."""

from __future__ import annotations

import http.server
import io
import json
import os
import subprocess
import tempfile
import threading
import time
import unittest
from typing import Any, List
from contextlib import redirect_stderr, redirect_stdout

from ratchets import gate_base as gate
from ratchets import tool_git, tool_http

# Every scratch git command reads no user or system config, commits as a fixed, unsigned identity, and starts no
# background gc or maintenance: a detached child writing into .git while tearDown removes it fails the cleanup with
# "Directory not empty: .git" (the writer was not caught, so the cleanup also retries).
GIT_ENV = {"GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1"}
# git exports these to a hook for the repository being pushed; left set, the scratch repository's git commands run in THAT one
# (a pre-push hook's run of this spec committed into the pushed clone and flipped its core.bare, 2026-12-17)
INHERITED_REPOSITORY = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_PREFIX", "GIT_OBJECT_DIRECTORY",
                        "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_QUARANTINE_PATH")
IDENTITY = ("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "-c", "commit.gpgsign=false",
            "-c", "gc.auto=0", "-c", "maintenance.auto=false")
CLEANUP_ATTEMPTS = 5


class GateBaseTest(unittest.TestCase):
    def setUp(self) -> None:
        self.old_cwd, self.old_env = os.getcwd(), dict(os.environ)
        self.tmp = tempfile.TemporaryDirectory()
        os.chdir(self.tmp.name)
        os.environ.update(GIT_ENV)
        for name in INHERITED_REPOSITORY:
            os.environ.pop(name, None)
        self.git("init", "-q", "-b", "main")
        # main: root - passed - first (its run cancelled) - second (this push; before = first)
        self.root = self.commit("root")
        self.passed = self.commit("passed")
        self.first = self.commit("first")
        self.second = self.commit("second")
        self.git("update-ref", "refs/remotes/origin/main", self.second)
        self.repo = tool_git.SubprocessGitRepo.here()

    def tearDown(self) -> None:
        os.chdir(self.old_cwd)
        os.environ.clear()
        os.environ.update(self.old_env)
        for attempt in range(CLEANUP_ATTEMPTS):
            try:
                self.tmp.cleanup()
                return
            except OSError:
                if attempt == CLEANUP_ATTEMPTS - 1:
                    raise
                time.sleep(0.2)

    def git(self, *args: str) -> str:
        return subprocess.run(["git", *IDENTITY, *args], check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, name: str) -> str:
        self.git("commit", "-q", "--allow-empty", "-m", name)
        return self.git("rev-parse", "HEAD")

    def judged(self, base: str, after: str) -> List[str]:
        return self.git("rev-list", "--reverse", f"{base}..{after}").split()

    def test_a_cancelled_push_is_judged_by_the_next_run(self) -> None:
        base = gate.gate_base(self.second, "main", self.repo, lambda: [self.passed, self.root])
        self.assertEqual(base, self.passed)
        self.assertEqual(self.judged(base, self.second), [self.first, self.second])

    def test_a_passed_head_off_this_history_is_skipped(self) -> None:
        self.git("checkout", "-q", "-b", "gone", self.root)
        gone = self.commit("force-pushed away")
        self.git("checkout", "-q", "main")
        self.assertEqual(gate.gate_base(self.second, "main", self.repo, lambda: [gone, self.passed]), self.passed)

    def test_a_rerun_of_a_passed_commit_judges_from_the_pass_before(self) -> None:
        self.assertEqual(gate.gate_base(self.second, "main", self.repo, lambda: [self.second, self.passed]), self.passed)

    def test_main_with_no_passed_ancestor_fails_loudly(self) -> None:
        with self.assertRaises(gate.NoBase):
            gate.gate_base(self.second, "main", self.repo, lambda: [])

    def test_a_new_branch_is_judged_from_its_fork_point(self) -> None:
        self.git("checkout", "-q", "-b", "topic", self.second)
        topic = [self.commit("topic one"), self.commit("topic two")]
        base = gate.gate_base(topic[-1], "topic", self.repo, lambda: [])
        self.assertEqual(base, self.second)
        self.assertEqual(self.judged(base, topic[-1]), topic)

    def test_a_branch_that_took_main_in_after_its_last_pass_is_judged_from_its_fork_point(self) -> None:
        # A bot branch passed at `passed`, then main moved on (first, second: main's gate judged them) and the branch
        # took main in again. The passed head is still an ancestor, but from it the range holds main's own commits,
        # judged a second time against rules they already passed (a consumer's weekly update branch, 2026-12-29).
        self.git("checkout", "-q", "-b", "update", self.passed)
        old_update = self.commit("update before main moved")
        self.git("merge", "-q", "--no-edit", "-m", "take main in", self.second)
        update = self.commit("update after main moved")
        base = gate.gate_base(update, "update", self.repo, lambda: [old_update])
        self.assertEqual(base, self.second)
        self.assertNotIn(self.first, self.judged(base, update))

    def test_a_branch_whose_last_pass_is_past_its_fork_point_is_judged_from_that_pass(self) -> None:
        self.git("checkout", "-q", "-b", "topic", self.second)
        passed_on_topic = self.commit("topic one, passed")
        later = self.commit("topic two")
        self.assertEqual(gate.gate_base(later, "topic", self.repo, lambda: [passed_on_topic]), passed_on_topic)

    def test_since_wins_and_must_be_an_ancestor(self) -> None:
        def unasked() -> List[str]:
            raise AssertionError("the runs are not read when --since is given")
        self.assertEqual(gate.gate_base(self.second, "main", self.repo, unasked, since=self.root), self.root)
        with self.assertRaises(gate.NoBase):
            gate.gate_base(self.first, "main", self.repo, unasked, since=self.second)

    def test_cli_without_a_token_exits_2_and_prints_no_base(self) -> None:
        os.environ.pop("GITHUB_TOKEN", None)
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            status = gate.main(["--workflow", "ci.yml", "--after", self.second, "--branch", "main"])
        self.assertEqual((status, out.getvalue()), (2, ""))
        self.assertIn("GITHUB_TOKEN", err.getvalue())

    def test_cli_prints_the_since_base(self) -> None:
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(io.StringIO()):
            status = gate.main(["--workflow", "ci.yml", "--after", self.second, "--branch", "main", "--since",
                                self.passed])
        self.assertEqual((status, out.getvalue().strip()), (0, self.passed))

    def test_cli_reads_the_named_workflows_passed_runs_and_judges_the_cancelled_push(self) -> None:
        with FakeRunsApi(200, {"total_count": 2, "workflow_runs": [{"head_sha": self.passed},
                                                                    {"head_sha": self.root}]}) as api:
            os.environ.update(GITHUB_TOKEN="t0ken", GITHUB_REPOSITORY="owner/example", GITHUB_API_URL=api.url)
            out = io.StringIO()
            with redirect_stdout(out), redirect_stderr(io.StringIO()):
                status = gate.main(["--workflow", "main-pipeline.yml", "--after", self.second, "--branch", "main"])
        self.assertEqual((status, out.getvalue().strip()), (0, self.passed))
        self.assertEqual(api.paths, ["/repos/owner/example/actions/workflows/main-pipeline.yml/runs"
                                     "?branch=main&status=success&per_page=100"])
        self.assertEqual(api.authorization, ["Bearer t0ken"])

    def test_the_runs_are_read_through_the_injected_http_with_the_token_and_a_failure_is_no_base(self) -> None:
        url = gate.runs_url("https://api.example.test", "owner/example", "ci.yml", "main")
        http = tool_http.FakeHttp({url: json.dumps({"total_count": 2, "workflow_runs": [{"head_sha": "b"}, {"head_sha": "a"}]}).encode()})
        with redirect_stderr(io.StringIO()):
            heads = gate.github_passed_heads(http, "owner/example", "ci.yml", "main", "t0ken", "https://api.example.test")
        self.assertEqual(["b", "a"], heads)
        self.assertEqual([(url, "Bearer t0ken")], [(u, h["Authorization"]) for u, h in http.requests])
        for answer in (tool_http.HttpError("HTTP Error 500"), b"not json", b'{"workflow_runs": [{"id": 1}]}'):
            with self.subTest(answer=answer), self.assertRaises(gate.NoBase):
                gate.github_passed_heads(tool_http.FakeHttp({url: answer}), "owner/example", "ci.yml", "main", "t0ken",
                                         "https://api.example.test")

    def test_passed_heads_need_the_token_and_repository_in_the_environment(self) -> None:
        with self.assertRaisesRegex(gate.NoBase, "GITHUB_TOKEN"):
            gate.passed_heads_from({}, tool_http.FakeHttp({}), "ci.yml", "main")

    def test_an_unreadable_or_malformed_runs_answer_is_no_base(self) -> None:
        for status, body in [(500, {"message": "boom"}), (200, {"total_count": 0}), (200, ["not", "an", "object"]),
                             (200, {"workflow_runs": [{"id": 1}]})]:
            with self.subTest(status=status, body=body), FakeRunsApi(status, body) as api:
                with self.assertRaises(gate.NoBase), redirect_stderr(io.StringIO()):
                    gate.github_passed_heads(tool_http.UrllibHttp(), "owner/example", "ci.yml", "main", "t0ken", api.url)

    def test_cli_reads_the_workflow_and_main_branch_from_the_registry(self) -> None:
        with open("ratchets.tsv", "w") as f:
            f.write("setting\tgate-workflow\tgate.yml\nsetting\tmain-branch\ttrunk\n")
        with FakeRunsApi(200, {"total_count": 0, "workflow_runs": []}) as api:
            os.environ.update(GITHUB_TOKEN="t0ken", GITHUB_REPOSITORY="owner/example", GITHUB_API_URL=api.url)
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                status = gate.main(["--after", self.second, "--branch", "main"])
        self.assertEqual(api.paths, ["/repos/owner/example/actions/workflows/gate.yml/runs"
                                     "?branch=main&status=success&per_page=100"])
        # `main` is not the registry's main branch (trunk): judged from its fork point off origin/main
        self.assertEqual((status, out.getvalue().strip()), (0, self.second))

    def test_cli_with_no_workflow_anywhere_exits_2(self) -> None:
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            status = gate.main(["--after", self.second, "--branch", "main"])
        self.assertEqual((status, out.getvalue()), (2, ""))
        self.assertIn("gate-workflow", err.getvalue())


class FakeRunsApi:
    """A loopback stand-in for GitHub's workflow-runs API: answers every GET with `status` and `body`, records paths."""

    def __init__(self, status: int, body: object) -> None:
        self.status, self.body, self.paths, self.authorization = status, json.dumps(body).encode(), [], []

    def __enter__(self) -> "FakeRunsApi":
        fake = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802 - the http.server hook's name
                fake.paths.append(self.path)
                fake.authorization.append(self.headers.get("Authorization"))
                self.send_response(fake.status)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(fake.body)

            def log_message(self, format: str, *args: Any) -> None:
                pass

        self.server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
        return self

    def __exit__(self, *exc: object) -> None:
        self.server.shutdown()
        self.server.server_close()


if __name__ == "__main__":
    unittest.main()
