import os, pathlib, subprocess, tempfile, unittest

SCRIPT = pathlib.Path(__file__).resolve().parents[2] / "bin" / "check-private-names"
# A made-up consumer: the real list is never in this repository.
NAMES = "# test list\nacme" + "corp\n\\b(?:\\d{1,3}\\.){3}\\d{1,3}\\b\ncode:\\bcommon" + "_test\\b|\\bwidget" + "ctl\n"

def run_in(files, names=NAMES, env=None, flag=True):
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

class PrivateNames(unittest.TestCase):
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
