"""bin/ratchets (the library's own gates in one run): every gate runs whatever an earlier one answered, and the exit is the worst
answer (2 could not measure over 1 violation over 0). Runs the real script from a scratch copy of bin/, with a stub
`measure-self` and `measure-coverage` beside it and a stub `python3` first on PATH that answers each `-m ratchets.<gate>` from the environment."""
import os
import shutil
import subprocess
import tempfile
import unittest
from typing import Dict, List, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(os.path.dirname(os.path.dirname(HERE)), "bin", "ratchets")

STUB_PYTHON = """#!/bin/bash
# answers `python3 -B -m ratchets.<gate> ...` with the exit code $EXIT_<gate> (0 when unset) and logs the gate
gate="${3#ratchets.}"
echo "$gate" >> "$GATES_LOG"
code_var="EXIT_$gate"
exit "${!code_var:-0}"
"""


def write_executable(path: str, text: str) -> None:
    with open(path, "w") as handle:
        handle.write(text)
    os.chmod(path, 0o755)


def run_script(exits: Dict[str, int], measure_exit: int = 0) -> Tuple[int, List[str], List[str]]:
    """bin/ratchets' exit code, the gates it ran (each answering its `exits` code) and the files it left in the temp folder."""
    with tempfile.TemporaryDirectory() as scratch:
        bin_dir, stubs = os.path.join(scratch, "bin"), os.path.join(scratch, "stubs")
        os.makedirs(bin_dir)
        os.makedirs(stubs)
        shutil.copy(SCRIPT, os.path.join(bin_dir, "ratchets"))
        write_executable(os.path.join(bin_dir, "measure-self"), f"#!/bin/bash\nexit {measure_exit}\n")
        write_executable(os.path.join(bin_dir, "measure-coverage"), "#!/bin/bash\nexit 0\n")
        # macOS's bare `mktemp` ignores TMPDIR: the stub makes the file where the test counts, whatever arguments it is asked with
        write_executable(os.path.join(stubs, "mktemp"), 'exec /usr/bin/mktemp "$TMPDIR/tmp.XXXXXX"\n')
        temp = os.path.join(scratch, "temp")
        os.makedirs(temp)
        write_executable(os.path.join(stubs, "python3"), STUB_PYTHON)
        log = os.path.join(scratch, "gates.log")
        env = {"PATH": f"{stubs}:/usr/bin:/bin", "GATES_LOG": log, "TMPDIR": temp, **{f"EXIT_{gate}": str(code) for gate, code in exits.items()}}
        code = subprocess.run(["bash", os.path.join(bin_dir, "ratchets")], env=env, capture_output=True, text=True).returncode
        ran = open(log).read().split() if os.path.exists(log) else []
        return code, ran, os.listdir(temp)


def run_gates(exits: Dict[str, int]) -> Tuple[int, List[str]]:
    code, ran, _ = run_script(exits)
    return code, ran


class BinRatchetsTest(unittest.TestCase):
    def test_every_gate_runs_and_the_exit_is_the_worst_answer(self):
        code, ran = run_gates({"design_check": 2, "shell_gate": 1, "naming_lint": 1})
        self.assertIn("tables", ran)
        self.assertEqual(ran[-1], "uncovered_gate", ran)
        self.assertEqual(code, 2)

    def test_two_violations_still_run_every_gate(self):
        code, ran = run_gates({"overlap": 1, "py_types": 1})
        self.assertEqual(ran[-1], "uncovered_gate", ran)
        self.assertEqual(code, 1)

    def test_all_gates_holding_is_exit_0(self):
        code, ran = run_gates({})
        self.assertGreater(len(ran), 8, ran)
        self.assertEqual(code, 0)

    def test_the_measure_log_is_removed_on_every_exit_path(self):
        for why, exits, measure_exit, expected in (("clean", {}, 0, 0), ("violation", {"overlap": 1}, 0, 1), ("could not measure", {}, 1, 2)):
            with self.subTest(why):
                code, _, left = run_script(exits, measure_exit)
                self.assertEqual((code, left), (expected, []))


if __name__ == "__main__":
    unittest.main()
