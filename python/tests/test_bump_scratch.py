"""The bump's scratch path (java.io.tmpdir of a run) and its guard against sbt's fork socket path outgrowing macOS's sun_path."""
import unittest

from ratchets import bump_run

from test_bump import at, bump


class ScratchPathTest(unittest.TestCase):
    """sbt binds its forked-test socket at <java.io.tmpdir>/.sbt-fork-ipc/fork-<20 digits>.sock; macOS refuses a path over 104 bytes."""

    def test_the_old_layout_under_the_cache_was_over_the_limit(self):
        old = "/Users/someone/.cache/ratchets-bump/v0.42.0-1766534400/service-b/tmp"
        self.assertGreater(bump_run.fork_socket_length(old), bump_run.SOCKET_PATH_LIMIT)

    def test_the_scratch_of_the_largest_run_fits(self):
        worst = f"{bump_run.SCRATCH_ROOT}/{10 ** 10 - 1}-99"
        self.assertLessEqual(bump_run.fork_socket_length(worst), bump_run.SOCKET_PATH_LIMIT)

    def test_a_scratch_root_whose_socket_is_too_long_refuses_the_consumer_naming_the_path(self):
        runner = at("v0.8.1")
        long_root = "/tmp/" + "x" * 80
        code, said = bump(runner, only=["service-b"], scratch_root=long_root)
        self.assertEqual(code, 1)
        self.assertIn(f"{long_root}/1000-1", said)
        self.assertIn("Unix domain path too long", said)
        self.assertEqual(runner.ran_text("worktree add"), [])

    def test_a_scratch_root_at_the_limit_is_accepted(self):
        probe = bump_run.fork_socket_length("/1000-1")
        root = "/" + "x" * (bump_run.SOCKET_PATH_LIMIT - probe - 1)
        self.assertEqual(bump_run.fork_socket_length(f"{root}/1000-1"), bump_run.SOCKET_PATH_LIMIT)
        self.assertEqual(bump(at("v0.8.1"), only=["service-b"], scratch_root=root)[0], 0)
