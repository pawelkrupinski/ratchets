"""THE CONCEPT MEASURE over Python: the boilerplate a script or a class needs that is no concept -- path bootstraps, the
script's own location, an option table, a constructor storing its collaborators, a one-call delegation -- each next to the
nearest real duplicate that must still match. Rewritten with neutral names from false matches a consumer reported
(2026-12-24)."""
from __future__ import annotations

import unittest
from typing import List

from test_concept_groups import found, names


def matched(*sources: str) -> List[List[str]]:
    return [names(group) for group in found(*sources)]


# the same bootstrap written as a slice assignment, an `+=` and a guarded insert: every form of a `sys.path` edit is header
SLICED_HEADER = '''
import os
import sys
sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)), os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib")]
from shared import paths  # noqa: E402
'''
GUARDED_HEADER = '''
import os
import sys
if os.path.dirname(__file__) not in sys.path:
    sys.path.insert(0, os.path.dirname(__file__))
sys.path += [os.path.join(os.path.dirname(__file__), "lib"), os.path.join(os.path.dirname(__file__), "ci")]
from shared import paths  # noqa: E402
'''
# a script's top-level loop that edits `sys.path` among other work: logic, not a header (only a bare edit, or a guard holding
# edits alone, is header)
PLUGINS = '''
import os
import sys
loaded = []
for plugin in sorted(os.listdir(PLUGINS)):
    folder = os.path.join(PLUGINS, plugin)
    if os.path.isdir(folder) and not plugin.startswith("_"):
        sys.path.insert(0, folder)
        loaded.append(plugin)
'''


class PathBootstraps(unittest.TestCase):
    def test_every_form_of_a_path_edit_is_header(self) -> None:
        self.assertEqual([], matched(SLICED_HEADER, SLICED_HEADER.replace('"lib"', '"tools"')))
        self.assertEqual([], matched(GUARDED_HEADER, GUARDED_HEADER.replace('"ci"', '"bin"')))

    def test_a_top_level_loop_editing_the_path_is_logic(self) -> None:
        self.assertEqual([["m0.py:<module>", "m1.py:<module>"]],
                         matched(PLUGINS, PLUGINS.replace("plugin", "extension").replace("folder", "place")))


# a script's own location, worked out by path arithmetic from `__file__` alone: at the top level a header constant, inside a
# function (an option's default) one token, so two programs alike only there do not match
LOCATED = '''
import os
import sys
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
SOURCE = os.path.join(ROOT, "data", "rows.tsv")
if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
'''
LOCATED_DEFAULT_A = '''
def main(argv):
    parser = argparse.ArgumentParser(description="Lists the rows.")
    parser.add_argument("--root", default=os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    args = parser.parse_args(argv)
    return listed(args.root)
'''
LOCATED_DEFAULT_B = '''
def main(argv):
    cli = argparse.ArgumentParser(description=DOC)
    cli.add_argument("--root", default=os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    options = cli.parse_args(argv)
    try:
        return checked(options.root, Files.here())
    except Unreadable as error:
        return failed(error)
'''
# the checkout found by walking up from the script: path arithmetic with a loop and a decision, still a concept
CHECKOUT = '''
def checkout_root():
    here = os.path.dirname(os.path.abspath(__file__))
    while not os.path.exists(os.path.join(here, ".git")):
        parent = os.path.dirname(here)
        if parent == here:
            raise SystemExit("not inside a checkout")
        here = parent
    return here
'''


class LocatedPaths(unittest.TestCase):
    def test_the_scripts_own_location_is_no_concept(self) -> None:
        self.assertEqual([], matched(LOCATED, LOCATED.replace("HERE", "BIN").replace('"data"', '"lib"')))
        self.assertEqual([], matched(LOCATED_DEFAULT_A, LOCATED_DEFAULT_B))

    def test_a_walk_up_from_the_script_is_a_concept(self) -> None:
        self.assertEqual([["m0.py:checkout_root", "m1.py:repository"]],
                         matched(CHECKOUT, CHECKOUT.replace("here", "place").replace("checkout_root", "repository")))


# two programs' mains, alike in their scaffold (parse, run one call, report a failure) but adding other options: the option
# table is a table of calls inside a function with logic, compared by its literals as a table alone is
MAIN_A = '''
def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=".")
    parser.add_argument("--since", type=int, default=7)
    args = parser.parse_args(argv)
    try:
        report = build(args.root, args.since)
    except Unreadable as error:
        print(f"{TOOL}: {error}", file=sys.stderr)
        return 2
    print(report)
    return 0
'''
MAIN_B = '''
def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--repo", required=True)
    cli.add_argument("--json", action="store_true")
    cli.add_argument("--limit", type=int, default=50)
    options = cli.parse_args(argv)
    try:
        rows = listing(options.repo, options.limit)
    except Unreadable as error:
        print(f"{TOOL}: {error}", file=sys.stderr)
        return 2
    print(render(rows, options.json))
    return 0
'''


class OptionTables(unittest.TestCase):
    def test_two_mains_adding_other_options(self) -> None:
        self.assertEqual([], matched(MAIN_A, MAIN_B))

    def test_a_main_with_the_same_options_and_other_names(self) -> None:
        renamed = MAIN_A.replace("parser", "cli").replace("args", "options").replace("report", "summary")
        self.assertEqual([["m0.py:main", "m1.py:main"]], matched(MAIN_A, renamed.replace("print(summary)", "print(summary.strip())")))


# two constructors that only store their collaborators (one field worked out by a call): wiring, no concept
STORES_A = '''
class Judge:
    def __init__(self, root, country, out, env, runner, actions, files):
        self.files = files
        self.root = root
        self.country = country
        self.out = out
        self.env = env
        self.runner = runner
        self.actions = actions
        self.fixtures = os.path.join(root, "test/fixtures")
'''
STORES_B = '''
class Replayer:
    def __init__(self, root, country, heap, out, env, processes, files):
        self.files = files
        self.root = root
        self.country = country
        self.heap = heap
        self.out = out
        self.env = env
        self.processes = processes
        self.fixtures = os.path.join(root, "test/fixtures")
        self.code = 0
'''
# a constructor that checks what it stores: logic beyond the stores, a concept again
CHECKED_STORES = '''
class Judge:
    def __init__(self, root, country, out, env, runner, files):
        if not files.is_dir(root):
            raise ValueError(f"no checkout at {root}")
        self.files = files
        self.root = root
        self.country = country.lower()
        self.out = out
        self.env = env
        self.runner = runner
'''

# two adapters forwarding to one runner with its long argument list: a delegation, its call long enough for a fragment
FORWARD_A = '''
class Shell:
    def run(self, command, env, timeout):
        return self.runner.run(command, env=dict(self.env, **env), timeout=timeout, check=False, capture=True, cwd=self.root,
                               user=self.user, group=self.group)
'''
FORWARD_B = '''
class Probe:
    def call(self, argv, extra, seconds):
        return self.runner.run(argv, env=dict(self.env, **extra), timeout=seconds, check=False, capture=True, cwd=self.root,
                               user=self.user, group=self.group)
'''
# the same forwarding call behind a check: logic beyond the delegation, a concept again
CHECKED_FORWARD = '''
class Shell:
    def run(self, command, env, timeout):
        if not command:
            raise ValueError("nothing to run")
        return self.runner.run(command, env=dict(self.env, **env), timeout=timeout, check=False, capture=True, cwd=self.root,
                               user=self.user, group=self.group)
'''


class Wiring(unittest.TestCase):
    def test_two_constructors_storing_their_collaborators(self) -> None:
        self.assertEqual([], matched(STORES_A, STORES_B))

    def test_a_constructor_checking_what_it_stores(self) -> None:
        self.assertEqual([["m0.py:Judge.__init__", "m1.py:Replayer.__init__"]],
                         matched(CHECKED_STORES, CHECKED_STORES.replace("Judge", "Replayer").replace("runner", "processes")))

    def test_two_delegations_with_one_long_call(self) -> None:
        self.assertEqual([], matched(FORWARD_A, FORWARD_B))

    def test_a_delegation_behind_a_check(self) -> None:
        self.assertEqual([["m0.py:Shell.run", "m1.py:Probe.run"]],
                         matched(CHECKED_FORWARD, CHECKED_FORWARD.replace("Shell", "Probe").replace("command", "argv")))

# two scripts sharing only two type aliases (34 tokens, under a fragment) and the entry guard: the guard is the same line in every
# script, no concept, so the run it would lengthen to 46 tokens is not one
ALIASES = '''
Capture = Callable[[Sequence[str], Mapping[str, str]], Tuple[int, str]]  # argv, extra environment -> (status, stdout)
Stream = Callable[[Sequence[str], Mapping[str, str]], int]  # the same, its output left in the log: the status
'''
GUARD = '''
if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
'''
FIRST_SCRIPT = 'TOOLS = ["a.sh", "b.sh"]\n' + ALIASES + GUARD
SECOND_SCRIPT = 'CHECK = os.path.join(HERE, "check.sh")\nJFR = os.path.join(HERE, "jfr.sh")\n' + ALIASES + GUARD
# the same guard holding logic (a loop over the arguments) is script logic: the same run is a concept
LOOPING_GUARD = '''
if __name__ == "__main__":
    for argument in sys.argv[1:]:
        main(argument)
'''


class EntryGuard(unittest.TestCase):
    def test_the_guard_calling_main_lengthens_no_run(self) -> None:
        self.assertEqual([], matched(FIRST_SCRIPT, SECOND_SCRIPT))

    def test_a_guard_holding_logic_is_a_concept(self) -> None:
        self.assertEqual([["m0.py:<module>", "m1.py:<module>"]],
                         matched(FIRST_SCRIPT.replace(GUARD, LOOPING_GUARD), SECOND_SCRIPT.replace(GUARD, LOOPING_GUARD)))


if __name__ == "__main__":
    unittest.main()
