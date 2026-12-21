import os, pathlib, subprocess, sys, tempfile, unittest
from typing import Dict, Mapping, Optional, Union

SCRIPT = pathlib.Path(__file__).resolve().parents[2] / "bin" / "check-private-names"
# A made-up consumer: the real list is never in this repository.
NAMES = "# test list\nacme" + "corp\n\\b(?:\\d{1,3}\\.){3}\\d{1,3}\\b\ncode:\\bcommon" + "_test\\b|\\bwidget" + "ctl\n"

def run_in(files: Mapping[str, str], names: Optional[str] = NAMES, env: Optional[Dict[str, str]] = None,
           flag: bool = True) -> "subprocess.CompletedProcess[str]":
    with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as home:
        subprocess.run(["git", "init", "-q", d], check=True)
        for name, text in files.items():
            (pathlib.Path(d) / name).parent.mkdir(parents=True, exist_ok=True)
            (pathlib.Path(d) / name).write_text(text)
        command = [str(SCRIPT), "--root", d]
        if names is not None and flag:
            (pathlib.Path(home) / "n.txt").write_text(names)
            command += ["--names", str(pathlib.Path(home) / "n.txt")]
        environment = {"PATH": os.environ["PATH"], "HOME": home, **(env or {})}
        return subprocess.run(command, capture_output=True, text=True, env=environment)

def run_plain(directory: Union[str, pathlib.Path], names: str = NAMES, git: bool = True) -> "subprocess.CompletedProcess[str]":
    """The script over `directory` as it is (no git init), the list in a file of its own."""
    with tempfile.TemporaryDirectory() as home:
        (pathlib.Path(home) / "n.txt").write_text(names)
        environment = {"PATH": os.environ["PATH"] if git else "/nonexistent", "HOME": home}
        return subprocess.run([sys.executable, str(SCRIPT), "--root", str(directory), "--names", str(pathlib.Path(home) / "n.txt")],
                              capture_output=True, text=True, env=environment)

def assert_one_line_reason(case: unittest.TestCase, result: "subprocess.CompletedProcess[str]") -> None:
    case.assertEqual(2, result.returncode, result.stderr)
    case.assertNotIn("Traceback", result.stderr)
    case.assertEqual(1, len(result.stderr.strip().splitlines()), result.stderr)
    case.assertNotIn("acme" + "corp", result.stdout + result.stderr)

class PrivateNames(unittest.TestCase):
    def test_outside_a_git_repository_is_could_not_check(self):
        with tempfile.TemporaryDirectory() as d:
            (pathlib.Path(d) / "a.txt").write_text("host: acme" + "corp\n")
            assert_one_line_reason(self, run_plain(d))
    def test_a_missing_root_is_could_not_check(self):
        assert_one_line_reason(self, run_plain("/nonexistent-root-dir"))
    def test_no_git_binary_is_could_not_check(self):
        with tempfile.TemporaryDirectory() as d:
            subprocess.run(["git", "init", "-q", d], check=True)
            (pathlib.Path(d) / "a.txt").write_text("x\n")
            assert_one_line_reason(self, run_plain(d, git=False))
    def test_an_unreadable_tracked_file_is_could_not_check(self):
        with tempfile.TemporaryDirectory() as d:
            subprocess.run(["git", "init", "-q", d], check=True)
            locked = pathlib.Path(d) / "locked.txt"
            locked.write_text("host: acme" + "corp\n")
            locked.chmod(0)
            try:
                assert_one_line_reason(self, run_plain(d))
            finally:
                locked.chmod(0o600)
    def test_an_invalid_pattern_is_could_not_check_and_not_echoed(self):
        result = run_in({"a.txt": "x\n"}, names="acme" + "corp(\n")
        assert_one_line_reason(self, result)
        self.assertNotIn("acme", result.stderr)
    def test_an_unreadable_list_is_could_not_check(self):
        with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as home:
            subprocess.run(["git", "init", "-q", d], check=True)
            (pathlib.Path(d) / "a.txt").write_text("x\n")
            names = pathlib.Path(home) / "n.txt"
            names.write_bytes(b"\xff\xfe acme" + b"corp\n")
            result = subprocess.run([sys.executable, str(SCRIPT), "--root", d, "--names", str(names)], capture_output=True, text=True,
                                    env={"PATH": os.environ["PATH"], "HOME": home})
            assert_one_line_reason(self, result)

    def test_clean_file_passes(self):
        self.assertEqual(0, run_in({"a.txt": "nothing private, 127.0.0.1 ok\n"}).returncode)
    def test_private_name_refused_and_never_printed(self):
        result = run_in({"a.txt": "host: acme" + "corp.example\n"})
        self.assertEqual(1, result.returncode)
        self.assertIn("a.txt:1", result.stderr)
        self.assertNotIn("acme" + "corp", result.stdout + result.stderr)
    def test_ip_refused(self):
        self.assertEqual(1, run_in({"a.txt": "10." + "1.2.3\n"}).returncode)
    def test_consumer_layout_name_in_library_code_refused(self):
        for name in ("common" + "_test", "widget" + "ctl"):
            self.assertEqual(1, run_in({"jvm/src/main/scala/A.scala": f"// {name}\n"}).returncode, name)
    def test_consumer_layout_name_outside_library_code_passes(self):
        self.assertEqual(0, run_in({"jvm/src/test/scala/A.scala": "// common" + "_test\n"}).returncode)
    def test_library_code_naming_a_framework_passes(self):
        self.assertEqual(0, run_in({"jvm/src/main/scala/A.scala": "// ZIO, Quill, Tapir and Pekko are profiles\n"}).returncode)
    def test_empty_repo_is_could_not_check(self):
        self.assertEqual(2, run_in({}).returncode)
    def test_missing_list_is_could_not_check(self):
        self.assertEqual(2, run_in({"a.txt": "x\n"}, names=None).returncode)
    def test_list_without_patterns_is_could_not_check(self):
        self.assertEqual(2, run_in({"a.txt": "x\n"}, names="# only a comment\n").returncode)
    def test_list_from_the_environment(self):
        planted = {"a.txt": "acme" + "corp\n"}
        self.assertEqual(1, run_in(planted, names=None, env={"RATCHETS_PRIVATE_NAMES": NAMES}).returncode)
        self.assertEqual(0, run_in({"a.txt": "fine\n"}, names=None, env={"RATCHETS_PRIVATE_NAMES": NAMES}).returncode)

if __name__ == "__main__":
    unittest.main()
