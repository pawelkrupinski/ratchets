"""A MEASURE-CHANGING RELEASE, END TO END: the steps a consumer's bump takes, run against two revisions of this library on a
tiny consumer-shaped repository built here, so a gap in how a release declares its differences shows on the library's own CI
before any tag, not one consumer round (~80 min of its CI) at a time (v0.37.0 to v0.37.3 took four such rounds).

The two revisions: `before` is this checkout's library; `after` is a copy of it with a test-only measure switch (the naming
rule reads the suffix `Keeper` and no longer `Handler`), so the measure changes while no real rule does. The consumer (built
by the before library) holds:

  pkg/store.py   StoreHandler, frozen in its baseline          the switch makes it FALL
  pkg/cache.py   CacheHandler, kept by its exemptions table    the switch STRIKES the exemption (the key is within its rule now)
  pkg/legacy/    AKeeper, BKeeper, CKeeper                     the switch makes them NEW; the bump introduces the scope
                                                               `pkg/legacy/` (limit 2) and keeps CKeeper as an exemption

Driven through the entry points a consumer runs (`python3 -m ratchets.parity_run rows|verdicts|updates --expected FILE`,
`python3 -m ratchets.design_check check --range` over the bump), it is green when the expected-diff table declares every
difference, and red, naming what is left, for each undeclared variant alone."""
from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from typing import Dict, List, Optional, Sequence, Tuple

from ratchets import config, frame_text, gate_frames, measured_rows, py_quality
from scratch_git import ROOT, isolated_env, scratch_git, scratch_repo

LIBRARY = os.path.join(ROOT, "python")
SWITCH_FILE = os.path.join("ratchets", "rules_table.py")
SWITCH_FROM = "tuple(dict.fromkeys(self.suffixes))"
SWITCH_TO = 'tuple(dict.fromkeys([s for s in self.suffixes if s != "Handler"] + ["Keeper"]))'
REGISTRY = "\n".join([
    "setting\tpython-roots\tpkg",
    "setting\tdesign-rules\tdesign-rules.tsv",
    "setting\tdesign-exemptions\tdesign-exemptions.tsv",
    "setting\tdesign-baseline\tdesign-baseline.tsv",
    "setting\tdesign-introductions\tdesign-introductions.tsv",
    "table\tdesign-exemptions.tsv\ttrailers=Naming:suffix,abbreviation|Design:effect,state,import-io,mixed,optional-boolean,thread-local|Coupling:fanout,distance,layer,unplaced,dircycle,databag,datafanout",
    "table\tdesign-introductions.tsv\ttrailers=Design:scope",
    "",
])
KEPT_WHY = "first-read tree: the naming rules now read it, its findings frozen once so they only fall afterwards"
DECLARED_WHY = "intended change 1: the switched measure reads the Keeper suffix and no longer Handler, so these rows move"
BASELINE = "design-baseline.tsv"
STORE = "suffix\tpkg/store.py:StoreHandler\t1"
CACHE = "suffix\tpkg/cache.py:CacheHandler\t1"
A, B, C = (f"suffix\tpkg/legacy/{n}.py:{n.upper()}Keeper\t1" for n in "abc")
EVERY_DIFFERENCE = (("+", A), ("+", B), ("+", C), ("-", STORE), ("-", CACHE))
PERTURB = '''import subprocess, sys
code, line, *command = sys.argv[1:]
done = subprocess.run(command)
if line:
    print(line, flush=True)
sys.exit(done.returncode if code == "-" else int(code))
'''


def exemption(line: str) -> str:
    kind, key, value = line.split("\t")
    return f"{kind}\t{key}\t2026-12-20\t{KEPT_WHY}\t{value}\n"


def switched_library(directory: str) -> str:
    """A copy of this library with the test-only measure switch: its `python` directory (the `defaults` beside it)."""
    shutil.copytree(os.path.join(LIBRARY, "ratchets"), os.path.join(directory, "python", "ratchets"),
                    ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(os.path.join(ROOT, "defaults"), os.path.join(directory, "defaults"))
    path = os.path.join(directory, "python", SWITCH_FILE)
    with open(path, encoding="utf-8") as handle:
        text = handle.read()
    if text.count(SWITCH_FROM) != 1:
        raise AssertionError(f"the measure switch no longer applies: {SWITCH_FROM} is not once in {SWITCH_FILE}")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text.replace(SWITCH_FROM, SWITCH_TO))
    return os.path.join(directory, "python")


def run_module(library: str, cwd: str, *argv: str, extra: Optional[Dict[str, str]] = None) -> Tuple[int, str]:
    """`python3 -B -m <argv>` in `cwd` with `library` importable, no git config of the run reaching it: exit and words."""
    env = isolated_env(os.environ, {"PYTHONPATH": library, **(extra or {})})
    done = subprocess.run([sys.executable, "-B", "-m", *argv], cwd=cwd, env=env, capture_output=True, text=True, timeout=600)
    return done.returncode, done.stdout + done.stderr


def module_command(library: str, *argv: str) -> str:
    """A judge or update command as parity_run takes it (split into words, no shell)."""
    return shlex.join(["env", f"PYTHONPATH={library}", sys.executable, "-B", "-m", *argv])


def write_files(repo: str, files: Dict[str, str]) -> None:
    for path, text in files.items():
        os.makedirs(os.path.dirname(os.path.join(repo, path)), exist_ok=True)
        with open(os.path.join(repo, path), "w", encoding="utf-8") as handle:
            handle.write(text)


def suffix_rows(baseline: str) -> List[str]:
    return [line for line in baseline.splitlines() if line.startswith("suffix\t")]


class ReleaseCase(unittest.TestCase):
    """The two library revisions and the consumer's main (two commits, its tables written by the before library), built once."""
    work: str
    after: str
    main: str
    rows_before: str
    rows_after: str
    perturb: str
    recorded: Tuple[Tuple[int, str], Tuple[int, str]]  # the before library's updates writing the consumer's main

    @classmethod
    def setUpClass(cls) -> None:
        cls.work = tempfile.mkdtemp(prefix="ratchets-release-")
        cls.after = switched_library(os.path.join(cls.work, "after"))
        cls.perturb = os.path.join(cls.work, "perturb.py")
        write_files(cls.work, {"perturb.py": PERTURB})
        cls.main = scratch_repo(os.path.join(cls.work, "consumer"))
        cls.recorded = (cls.updated_commit(cls.main, LIBRARY, {
            "ratchets.tsv": REGISTRY, "design-rules.tsv": "", "design-introductions.tsv": "",
            "design-exemptions.tsv": exemption(CACHE), "pkg/ok.py": "def fine(x):\n    return x\n",
            "pkg/store.py": "class StoreHandler:\n    pass\n", "pkg/cache.py": "class CacheHandler:\n    pass\n",
            **{f"pkg/legacy/{n}.py": f"class {n.upper()}Keeper:\n    pass\n" for n in "abc"}},
            "start\n\nNaming: CacheHandler is kept on purpose"
        ), cls.updated_commit(cls.main, LIBRARY, {"pkg/two.py": "def two():\n    return 2\n"}, "two"))
        cls.rows_before, cls.rows_after = (os.path.join(cls.work, "rows", side) for side in ("before", "after"))
        run_module(LIBRARY, cls.main, "ratchets.design_check", "check", "--range", "HEAD^..HEAD",
                   extra={measured_rows.ENVIRONMENT: cls.rows_before})
        run_module(cls.after, cls.main, "ratchets.design_check", "check", "--range", "HEAD^..HEAD",
                   extra={measured_rows.ENVIRONMENT: cls.rows_after})

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls.work, True)

    @staticmethod
    def updated_commit(repo: str, library: str, files: Dict[str, str], message: str) -> Tuple[int, str]:
        """The files written and staged (the gate reads tracked files), the design baseline updated by `library`, all
        committed (whatever the update wrote, as a push would carry it): the update's exit and words."""
        write_files(repo, files)
        scratch_git(repo, "add", "-A")
        updated = run_module(library, repo, "ratchets.design_check", "update")
        scratch_git(repo, "add", "-A")
        scratch_git(repo, "commit", "-q", "-m", message)
        return updated

    def expected(self, declared: Sequence[Tuple[str, str]]) -> str:
        """The consumer's expected-diff table declaring these row differences of the design baseline; its path."""
        directory = tempfile.mkdtemp(dir=self.work)
        path = os.path.join(directory, "expected-diff.tsv")
        write_files(directory, {"expected-diff.tsv": "".join(f"{BASELINE}\t{side}\t{line}\t{DECLARED_WHY}\n" for side, line in declared)})
        return path

    def parity(self, *argv: str, checkout: Optional[str] = None) -> Tuple[int, str]:
        """The candidate's parity harness, run from the consumer's checkout (its main unless `checkout`)."""
        return run_module(LIBRARY, checkout or self.main, "ratchets.parity_run", *argv)

    def rows(self, expected: str) -> Tuple[int, str]:
        return self.parity("rows", "--before", self.rows_before, "--after", self.rows_after, "--expected", expected)

    def verdicts(self, expected: str, after: Optional[str] = None) -> Tuple[int, str]:
        before = module_command(LIBRARY, "ratchets.design_check", "check", "--range", "{range}")
        judged = after or module_command(self.after, "ratchets.design_check", "check", "--range", "{range}")
        return self.parity("verdicts", "--before", before, "--after", judged, "--branch", "HEAD", "--expected", expected)

    def updates(self, expected: str, checkout: Optional[str] = None) -> Tuple[int, str]:
        before, after = (module_command(library, "ratchets.design_check", "update") for library in (LIBRARY, self.after))
        return self.parity("updates", "--before", before, "--after", after, "--file", BASELINE, "--expected", expected,
                           checkout=checkout)

    def scoped(self, limit: int) -> str:
        """A copy of the consumer's main with only the scope `pkg/legacy/` committed on top, `origin/main` at main: the scope
        is introduced on this branch, the baseline still the before library's. The copy."""
        repo = os.path.join(tempfile.mkdtemp(dir=self.work), "consumer")
        shutil.copytree(self.main, repo)
        scratch_git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
        write_files(repo, {"design-introductions.tsv": f"scope\tpkg/legacy/\t2026-12-20\t{KEPT_WHY}\t{limit}\n"})
        scratch_git(repo, "add", "-A")
        scratch_git(repo, "commit", "-q", "-m", "introduce pkg/legacy\n\nDesign: the switched naming rule reads pkg/legacy")
        return repo

    def perturbed(self, library: str, code: str, line: str) -> str:
        """A judge that says what `library`'s check says, then `line` (if any), and exits `code` (`-`: the check's own exit)."""
        check = ["env", f"PYTHONPATH={library}", sys.executable, "-B", "-m", "ratchets.design_check", "check", "--range", "{range}"]
        return shlex.join([sys.executable, "-B", self.perturb, code, line, *check])

    def bumped(self, limit: int, kept: Sequence[str]) -> Tuple[str, str, int]:
        """A copy of the consumer's main with the bump on top, its baseline written by the after library: the scope
        `pkg/legacy/` introduced with `limit`, CacheHandler's exemption struck, `kept` exempted. The copy, the bump's base and
        the update's exit."""
        repo = os.path.join(tempfile.mkdtemp(dir=self.work), "consumer")
        shutil.copytree(self.main, repo)
        base = scratch_git(repo, "rev-parse", "HEAD")
        updated = self.updated_commit(repo, self.after, {
            "design-introductions.tsv": f"scope\tpkg/legacy/\t2026-12-20\t{KEPT_WHY}\t{limit}\n",
            "design-exemptions.tsv": "".join(exemption(line) for line in kept)},
            "bump the library\n\nDesign: the switched naming rule's findings under pkg/legacy are frozen once\n"
            "Naming: CKeeper is kept on purpose")
        return repo, base, updated[0]

    def introduction_gate(self, repo: str, base: str) -> Tuple[int, str]:
        """The after library's design gate over the push from `base`: the range holds the commit introducing the scope."""
        return run_module(self.after, repo, "ratchets.design_check", "check", "--range", f"{base}..HEAD")


class DeclaredReleaseTest(ReleaseCase):
    def test_the_before_library_records_the_consumers_main(self) -> None:
        self.assertEqual([0, 0], [code for code, _ in self.recorded], self.recorded)

    def test_every_difference_declared_is_green_in_rows_verdicts_and_updates(self) -> None:
        expected = self.expected(EVERY_DIFFERENCE)
        for name, (code, said) in (("rows", self.rows(expected)), ("verdicts", self.verdicts(expected)),
                                   ("updates", self.updates(expected))):
            self.assertEqual(0, code, f"parity {name}: {said}")
            self.assertIn("explained differences" if name != "rows" else "5 expected differences", said, name)

    def test_the_bump_introducing_the_scope_with_a_kept_key_holds(self) -> None:
        repo, base, updated = self.bumped(limit=2, kept=[C])
        self.assertEqual(0, updated)
        code, said = self.introduction_gate(repo, base)
        self.assertEqual(0, code, said)
        with open(os.path.join(repo, BASELINE), encoding="utf-8") as handle:
            baseline = handle.read()
        self.assertEqual([A, B], suffix_rows(baseline))  # the fall recorded, the kept key and the struck exemption's key in no row


    def test_the_after_update_refusing_declared_rows_under_an_introduced_scope_is_explained(self) -> None:
        # a consumer's report (2026-12-22): `updates --expected` said "exit 0 -> 1 with no differing line" for this refusal
        repo = self.scoped(limit=2)  # three new rows under a scope of two: the after update refuses them, on stderr
        refused = run_module(self.after, repo, "ratchets.design_check", "update")
        self.assertEqual(1, refused[0], refused[1])
        self.assertIn("  - suffix pkg/legacy/c.py:CKeeper raised <=0 -> 1", refused[1])
        scratch_git(repo, "checkout", "-q", "--", ".")
        code, said = self.updates(self.expected(EVERY_DIFFERENCE), checkout=repo)
        self.assertEqual(0, code, said)
        self.assertIn("explained differences", said)


class UndeclaredReleaseTest(ReleaseCase):
    def without(self, line: str) -> str:
        return self.expected([d for d in EVERY_DIFFERENCE if d[1] != line])

    def test_an_undeclared_new_row_is_red_in_every_step(self) -> None:
        expected = self.without(A)
        code, said = self.rows(expected)
        self.assertEqual(1, code, said)
        self.assertIn("pkg/legacy/a.py:AKeeper", said)
        for name, (code, said) in (("verdicts", self.verdicts(expected)), ("updates", self.updates(expected))):
            self.assertEqual(1, code, f"{name}: {said}")
            self.assertIn("UNEXPLAINED", said, name)
            self.assertIn("pkg/legacy/a.py:AKeeper", said, name)

    def test_an_undeclared_fall_is_red(self) -> None:
        expected = self.without(STORE)
        code, said = self.rows(expected)
        self.assertEqual(1, code, said)
        self.assertIn("pkg/store.py:StoreHandler", said)
        code, said = self.verdicts(expected)
        self.assertEqual(1, code, said)
        self.assertIn("UNEXPLAINED +   - suffix pkg/store.py:StoreHandler", said)

    def test_an_undeclared_struck_exemption_is_red(self) -> None:
        expected = self.without(CACHE)
        code, said = self.rows(expected)
        self.assertEqual(1, code, said)
        self.assertIn("pkg/cache.py:CacheHandler", said)
        code, said = self.verdicts(expected)
        self.assertEqual(1, code, said)
        self.assertIn("UNEXPLAINED + DESIGN EXEMPTION REFUSED: suffix pkg/cache.py:CacheHandler", said)

    def test_an_exit_change_with_no_differing_line_is_red(self) -> None:
        code, said = self.verdicts(self.expected(EVERY_DIFFERENCE), after=self.perturbed(LIBRARY, "1", ""))
        self.assertEqual(1, code, said)
        self.assertIn("UNEXPLAINED exit 0 -> 1 with no differing line to explain it", said)

    def test_a_foreign_gates_frame_line_is_red(self) -> None:
        line = frame_text.GREW_PAST.format(title=py_quality.spec_for(config.Config()).title, baseline="quality-baseline.tsv")
        self.assertEqual(["PYTHON QUALITY"], [f.title for f in gate_frames.frames() if f.heads(line)])  # a library gate's frame
        code, said = self.verdicts(self.expected(EVERY_DIFFERENCE), after=self.perturbed(self.after, "-", line))
        self.assertEqual(1, code, said)
        self.assertEqual([f"  UNEXPLAINED + {line}  (names no declared key)"], unexplained(said))

    def test_a_finding_new_in_a_later_commit_under_the_scope_is_red(self) -> None:
        repo, base, _ = self.bumped(limit=3, kept=[C])  # room in the limit: the later finding is refused for its commit alone
        self.updated_commit(repo, self.after, {"pkg/legacy/d.py": "class DKeeper:\n    pass\n"}, "one more")
        code, said = self.introduction_gate(repo, base)
        self.assertEqual(1, code, said)
        self.assertIn("suffix pkg/legacy/d.py:DKeeper", said)
        self.assertNotIn("pkg/legacy/a.py", said)  # the introduction's own rows stay frozen

    def test_a_key_the_exemptions_table_does_not_keep_counts_against_the_limit(self) -> None:
        repo, base, _ = self.bumped(limit=2, kept=[])
        code, said = self.introduction_gate(repo, base)
        self.assertEqual(1, code, said)
        self.assertIn("suffix pkg/legacy/c.py:CKeeper", said)


def unexplained(said: str) -> List[str]:
    return [line for line in said.splitlines() if "UNEXPLAINED" in line]


if __name__ == "__main__":
    unittest.main()
