import pathlib, subprocess, tempfile, unittest

SCRIPT = pathlib.Path(__file__).resolve().parents[2] / "bin" / "check-private-names"

def run_in(files):
    with tempfile.TemporaryDirectory() as d:
        subprocess.run(["git", "init", "-q", d], check=True)
        for name, text in files.items():
            (pathlib.Path(d) / name).write_text(text)
        return subprocess.run([str(SCRIPT), "--root", d], capture_output=True, text=True).returncode

class PrivateNames(unittest.TestCase):
    def test_clean_file_passes(self):
        self.assertEqual(0, run_in({"a.txt": "nothing private, 127.0.0.1 ok\n"}))
    def test_private_host_refused(self):
        self.assertEqual(1, run_in({"a.txt": "host: private-name\n"}))
    def test_ip_refused(self):
        self.assertEqual(1, run_in({"a.txt": "10." + "1.2.3\n"}))
    def test_empty_repo_is_could_not_measure(self):
        self.assertEqual(2, run_in({}))

if __name__ == "__main__":
    unittest.main()
