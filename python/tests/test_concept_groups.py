"""THE CONCEPT MEASURE over Python (concept_python.py, concept_fragments.py, concept_groups.py): the shapes it must match and the ones
it must not, each rewritten with neutral names from a pair found in a real codebase while calibrating (2026-12-23: 30 pairs
sampled and judged by hand, 27 real)."""
from __future__ import annotations

import re
import unittest
from typing import List

from ratchets import concept_groups, concept_python
from ratchets.concept_units import Unit


def units_of(*sources: str) -> List[Unit]:
    return [unit for n, text in enumerate(sources) for unit in concept_python.units(f"m{n}.py", text)]


def found(*sources: str) -> List[concept_groups.Group]:
    return concept_groups.groups(units_of(*sources))


def names(group: concept_groups.Group) -> List[str]:
    return [f"{unit.file}:{unit.name}" for unit in group.members]


# ---- MUST MATCH: one concept written twice ----

# two unit parsers whose suffix tables and messages differ (a near match: a key and a few literals more)
DURATION = '''
import re
def seconds_of(text):
    """Seconds of `90`, `30m`."""
    found = re.fullmatch(r"\\s*(\\d+)\\s*([smh]?)\\s*", str(text))
    if not found:
        raise ValueError(f"not a duration: {text!r} (90, 30m)")
    return float(found.group(1)) * {"": 1, "s": 1, "m": 60, "h": 3600}[found.group(2)]
'''
SINCE = '''
import re
def since_of(value):
    match = re.fullmatch(r"\\s*(\\d+)\\s*([smhd]?)\\s*", str(value))
    if not match:
        raise ValueError(f"not a duration: {value!r} (7d, 36h)")
    return float(match.group(1)) * {"": 1, "s": 1, "m": 60, "h": 3600, "d": 86400}[match.group(2)]
'''

# the same run-a-tool-and-check helper with other names and messages
RUN_A = '''
import subprocess
def evaluate(target):
    out = subprocess.run(["tool", "eval", "--json", f"{ROOT}#{target}"], capture_output=True, text=True)
    if out.returncode != 0:
        raise Unreadable(f"{target}: would not evaluate: {out.stderr.strip()[-400:]}")
    return json.loads(out.stdout)
'''
RUN_B = '''
import subprocess
def listing():
    result = subprocess.run(["tool", "eval", "--json", f"{ROOT}#all", "--apply", "names"], capture_output=True, text=True)
    if result.returncode != 0:
        raise Unreadable(f"could not list: {result.stderr.strip()[-400:]}")
    return json.loads(result.stdout)
'''

# one claim, renewed and released: the same guarded read-check-write, the written value differing
CLAIM = '''
class Claim:
    def renew(self):
        try:
            store = self.store
            item = store.item("claim", self.key)
            if self.mine(item):
                store.update_item("claim", self.key, item["version"], self.lease(self.clock.time()))
        except Exception as error:
            report(f"claim {self.key[:10]}: could not renew ({str(error)[:120]})")

    def release(self):
        try:
            held = self.store
            row = held.item("claim", self.key)
            if self.mine(row):
                held.update_item("claim", self.key, row["version"], {"owner": None, "until": 0})
        except Exception as problem:
            report(f"claim {self.key[:10]}: could not give it up ({str(problem)[:120]})")
'''

# the same retry loop inside two functions that differ around it (a fragment, the functions themselves unlike)
RETRY = '''
        for attempt in range(5):
            try:
                answer = session.get(address, timeout=10)
                answer.raise_for_status()
                return answer.json()
            except ConnectionError as error:
                log.warning("retry %s: %s", attempt, error)
                time.sleep(2 ** attempt)
'''
FETCH_A = f'''
def fetch_items(session, address, limit):
    if limit <= 0:
        return []
    started = time.monotonic()
    print("fetching", address, started)
    if True:{RETRY}
    raise RuntimeError("gave up")
'''
FETCH_B = f'''
def fetch_one(session, url):
    address = url.rstrip("/")
    if True:{RETRY.replace("answer", "response")}
    return None
'''

# a script's own top-level logic, copied into a second script (no def at all: the module's statements are a unit)
BRACES = '''
import sys
lines = read(PATH)
for i, line in enumerate(lines):
    if not opener.match(line):
        continue
    depth = 0
    for j in range(i, len(lines)):
        depth += lines[j].count("{") - lines[j].count("}")
        if depth == 0:
            end = j
            break
    else:
        sys.exit("unbalanced braces from line %d" % (i + 1))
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

# the same argument-parser scaffold in two programs: calls alone, alike with their literals (a table of calls is one concept
# only when it passes the same literals)
SCAFFOLD = '''
import argparse
def main(argv):
    parser = argparse.ArgumentParser(description=DOC.split("\\n")[0])
    commands = parser.add_subparsers(dest="cmd", required=True)
    publish = commands.add_parser("publish")
    publish.add_argument("--url", required=True)
    publish.add_argument("--out", required=True)
    return run(parser.parse_args(argv))
'''

# two readers differing only in the two functions they compose
READERS = '''
def source_rows(repository, files):
    import measures
    return [f"{kind}\\t{key}\\t{value}" for path, text in sorted(measures.python_sources(repository, files).items())
            for kind, key, value in measures.python_rows(path, text)]

def other_rows(repository, files):
    import measures
    return [f"{kind}\\t{key}\\t{value}" for path, text in sorted(measures.script_sources(repository, files).items())
            for kind, key, value in measures.script_rows(path, text)]
'''


class MustMatch(unittest.TestCase):
    def test_a_parser_with_another_table_is_a_near_match(self) -> None:
        [group] = found(DURATION, SINCE)
        self.assertEqual(["m0.py:seconds_of", "m1.py:since_of"], names(group))
        self.assertIn("% of the normalised tokens alike", group.pairs[0].why)
        self.assertIn("names text->value", group.pairs[0].why)

    def test_a_run_and_check_helper_with_other_names(self) -> None:
        [group] = found(RUN_A, RUN_B)
        self.assertEqual(["m0.py:evaluate", "m1.py:listing"], names(group))

    def test_a_renew_and_its_release(self) -> None:
        [group] = found(CLAIM)
        self.assertEqual(["m0.py:Claim.renew", "m0.py:Claim.release"], names(group))

    def test_a_loop_inside_two_unlike_functions_is_a_fragment(self) -> None:
        [group] = found(FETCH_A, FETCH_B)
        self.assertEqual(["m0.py:fetch_items", "m1.py:fetch_one"], names(group))
        self.assertIn("run of statements", group.pairs[0].why)
        self.assertEqual((7, 15), (group.members[0].start, group.members[0].end))  # from `if True:` to the loop's last line

    def test_a_script_copied_at_the_top_level(self) -> None:
        [group] = found(BRACES, BRACES.replace("lines", "rows").replace("depth", "level"))
        self.assertEqual(["m0.py:<module>", "m1.py:<module>"], names(group))

    def test_a_top_level_loop_editing_the_path_is_logic(self) -> None:
        [group] = found(PLUGINS, PLUGINS.replace("plugin", "extension").replace("folder", "place"))
        self.assertEqual(["m0.py:<module>", "m1.py:<module>"], names(group))

    def test_a_walk_up_from_the_script_is_a_concept(self) -> None:
        [group] = found(CHECKOUT, CHECKOUT.replace("here", "place").replace("checkout_root", "repository"))
        self.assertEqual(["m0.py:checkout_root", "m1.py:repository"], names(group))

    def test_a_main_with_the_same_options_and_other_names(self) -> None:
        renamed = MAIN_A.replace("parser", "cli").replace("args", "options").replace("report", "summary")
        [group] = found(MAIN_A, renamed.replace("print(summary)", "print(summary.strip())"))
        self.assertEqual(["m0.py:main", "m1.py:main"], names(group))

    def test_a_constructor_checking_what_it_stores(self) -> None:
        [group] = found(CHECKED_STORES, CHECKED_STORES.replace("Judge", "Replayer").replace("runner", "processes"))
        self.assertEqual(["m0.py:Judge.__init__", "m1.py:Replayer.__init__"], names(group))

    def test_a_scaffold_of_calls_with_the_same_literals(self) -> None:
        [group] = found(SCAFFOLD, re.sub(r"\bparser\b", "cli", SCAFFOLD).replace("commands", "verbs"))
        self.assertTrue(group.pairs[0].why.startswith("same shape after renaming ("), group.pairs[0].why)

    def test_two_readers_composing_other_functions(self) -> None:
        [group] = found(READERS)
        self.assertEqual(["m0.py:source_rows", "m0.py:other_rows"], names(group))

    def test_reordered_keywords_and_a_flipped_comparison_are_one_shape(self) -> None:
        first = "def a(x, y):\n    z = call(x, first=1, second=y)\n    if z == None:\n        return y + 1\n    return z * 2\n"
        second = "def b(p, q):\n    r = call(p, second=q, first=1)\n    if None == r:\n        return q + 1\n    return r * 2\n"
        [one], [other] = units_of(first), units_of(second)
        self.assertEqual(one.shape, other.shape)


# ---- MUST NOT MATCH: alike by shape, not one concept ----

DELEGATIONS = '''
class Disk:
    def rename(self, source, target):
        os.rename(source, target)

    def move(self, source, target):
        shutil.move(source, target)

    def copy(self, source, target):
        shutil.copy(source, target)
'''
WRAPPERS = '''
def tool_capture(runner, env, script, command, args):
    return processes.capture_loudly(runner, tool_command(env, script, command, args))

def other_capture(runner, env, tool, command, args):
    return processes.capture_loudly(runner, other_command(env, tool, command, args))
'''
HEADER = '''
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))
from shared import paths  # noqa: E402
from shared import runner  # noqa: E402
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
'''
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
TABLE_A = '''
def add_status(commands):
    status = commands.add_parser("status", help="the current holder and since when")
    status.add_argument("--all", action="store_true", help="every holder, not only the current one")
    status.add_argument("--yes", action="store_true", help="answer for the operator")
    status.add_argument("--json", action="store_true", help="as JSON")
'''
TABLE_B = '''
def add_sweep(commands):
    sweep = commands.add_parser("sweep", help="the cleanup, once a day")
    sweep.add_argument("--dry-run", action="store_true", help="list what would go")
    sweep.add_argument("--now", action="store_true", help="run it whatever the hour")
    sweep.add_argument("--quiet", action="store_true", help="say nothing")
'''
CONSTANTS_A = '''
LIMIT = 30
NAME = "first"
ROWS = {"a": 1, "b": 2, "c": 3}
if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
'''
CONSTANTS_B = '''
LIMIT = 90
NAME = "second"
ROWS = {"x": 7, "y": 8, "z": 9}
if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
'''

# a table of rows alike but for their literals (with names blinded and literals as kinds too, every such table matched every
# other and itself: a fragment keeps the literals' texts)
ROW_TABLE = "def rules():\n    return (\n" + "".join(f'        Rule(name="row{n}", file="file{n}.txt", limit={n}),\n' for n in range(15)) + "    )\n"


class MustNotMatch(unittest.TestCase):
    def test_one_line_delegations_of_an_adapter(self) -> None:
        self.assertEqual([], found(DELEGATIONS))

    def test_a_pair_of_thin_wrappers(self) -> None:
        self.assertEqual([], found(WRAPPERS))

    def test_script_headers_and_path_bootstraps(self) -> None:
        self.assertEqual([], found(HEADER, HEADER.replace('"lib"', '"tools"'), HEADER))

    def test_every_form_of_a_path_edit_is_header(self) -> None:
        self.assertEqual([], [names(g) for g in found(SLICED_HEADER, SLICED_HEADER.replace('"lib"', '"tools"'))])
        self.assertEqual([], [names(g) for g in found(GUARDED_HEADER, GUARDED_HEADER.replace('"ci"', '"bin"'))])

    def test_the_scripts_own_location_is_no_concept(self) -> None:
        self.assertEqual([], [names(g) for g in found(LOCATED, LOCATED.replace("HERE", "BIN").replace('"data"', '"lib"'))])
        self.assertEqual([], [names(g) for g in found(LOCATED_DEFAULT_A, LOCATED_DEFAULT_B)])

    def test_two_mains_adding_other_options(self) -> None:
        self.assertEqual([], [names(g) for g in found(MAIN_A, MAIN_B)])

    def test_two_constructors_storing_their_collaborators(self) -> None:
        self.assertEqual([], [names(g) for g in found(STORES_A, STORES_B)])

    def test_two_tables_of_calls_passing_other_literals(self) -> None:
        self.assertEqual([], found(TABLE_A, TABLE_B))

    def test_two_scripts_constants_alike_only_by_kind(self) -> None:
        self.assertEqual([], found(CONSTANTS_A, CONSTANTS_B))

    def test_a_table_of_rows_alike_but_for_their_literals(self) -> None:
        self.assertEqual([], found(ROW_TABLE))

    def test_free_names_are_kept_so_other_calls_are_other_concepts(self) -> None:
        first = "def a(x):\n    y = load_json(x)\n    if y:\n        return y + 1\n    return 0\n"
        second = "def b(x):\n    y = load_yaml(x)\n    if y:\n        return y + 1\n    return 0\n"
        [one], [other] = units_of(first), units_of(second)
        self.assertNotEqual(one.shape, other.shape)


def near_copies(count: int) -> List[concept_groups.Group]:
    """`count` copies of one parser, each calling its own method: near alike, never the same."""
    return found(*(DURATION.replace("str(text)", f"str(text).strip_{n}()") for n in range(count)))


class Boilerplate(unittest.TestCase):
    def test_a_window_held_by_common_units_is_evidence(self) -> None:
        self.assertEqual([concept_groups.COMMON], [len(group.members) for group in near_copies(concept_groups.COMMON)])

    def test_a_window_held_by_more_than_common_units_is_no_evidence(self) -> None:
        whys = [pair.why for group in near_copies(concept_groups.COMMON + 1) for pair in group.pairs]
        self.assertTrue(whys)  # the fragment matches still found: the read happened
        self.assertEqual([], [why for why in whys if "normalised tokens alike" in why])


class Rows(unittest.TestCase):
    def test_a_group_is_a_row_per_file_holding_a_member(self) -> None:
        self.assertEqual([("concepts", "m0.py", 1.0), ("concepts", "m1.py", 1.0)], concept_groups.rows(found(RUN_A, RUN_B)))

    def test_a_file_holding_two_members_counts_both(self) -> None:
        self.assertEqual([("concepts", "m0.py", 2.0)], concept_groups.rows(found(RUN_A + RUN_B.replace("listing", "names"))))

    def test_a_source_that_does_not_parse_is_unreadable_naming_it(self) -> None:
        with self.assertRaisesRegex(ValueError, "^bad.py: .*SyntaxError"):
            concept_python.units("bad.py", "def broken(:\n")

    def test_a_source_nested_past_the_recursion_limit_is_unreadable_naming_it(self) -> None:
        with self.assertRaisesRegex(ValueError, "^deep.py: .*RecursionError"):
            concept_python.units("deep.py", "def f(x):\n    y = x\n    return " + "+".join(["x"] * 3000) + "\n")

    def test_the_match_is_deterministic(self) -> None:
        sources = (DURATION, SINCE, RUN_A, RUN_B, CLAIM, FETCH_A, FETCH_B)
        self.assertEqual([names(g) for g in found(*sources)], [names(g) for g in found(*sources)])
        self.assertEqual(4, len(found(*sources)))


if __name__ == "__main__":
    unittest.main()
