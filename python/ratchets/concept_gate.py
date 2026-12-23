"""THE CONCEPT DUPLICATION GATE: the same concept written twice -- other names, other literals, a few tokens more or less, or the
same run of statements inside two functions that differ around it -- which the token clone groups (`copies`, 50 tokens with names
as written) cannot see. The measure is concept_groups.py's over the units of each language the registry's `concept-languages`
names (`py`: the held Python of `python-roots`, concept_python.py; `js`: the tracked JS/TS/Svelte under `concept-js-roots`,
node/js-quality/concept_units.js), a path matching `concept-skip` (self-tests, fixtures, generated and vendored code) left out.

OPT-IN: a registry with no `concept-baseline` setting has no such gate (`check` is exit 2 naming the setting). A consumer turns it
on in one commit: the setting, a `floor <baseline>:concept-files N` row, the `table` row of its exceptions table and the baseline
`update` writes.

  concepts   <file>|<file>...   the members of every concept group spanning exactly those files      limit 0

A row only falls (update records it); a row added or raised is refused whatever a commit says (no trailer admits one: extract
the concept); a pair right as it stands is a dated row of the registry's `concept-exceptions` table (its `table` row carrying
`Duplication:concepts`), held to its limit instead.

  python3 -m ratchets.concept_gate check|update [--root DIR] [--range A..B]...   exit 0 holds, 1 violation, 2 could not measure
  python3 -m ratchets.concept_gate rows [--root DIR]     every row, nothing judged
  python3 -m ratchets.concept_gate groups [--root DIR]   every group, ranked by tokens x members: `score members tokens
                                                         language where... why` (what an extraction starts from)"""
from __future__ import annotations

import argparse
import re
import sys
from typing import Callable, Dict, List, Sequence, Tuple

from ratchets import baseline_ratchet
from ratchets import concept_groups
from ratchets import concept_js
from ratchets import concept_python
from ratchets import config
from ratchets import gate_run
from ratchets import js_tools
from ratchets import py_sources
from ratchets import tool_git
from ratchets.checkout import Checkout
from ratchets.concept_units import Unit

SCANNED = "concept-files"
KINDS = ("concepts",)
LANGUAGES = ("py", "js")
HEADER = """# THE CONCEPT DUPLICATION BASELINE (python3 -m ratchets.concept_gate update writes it; the gate holds every push to it).
# Every set of files a concept group spans, frozen at its members (concept_groups.py: one concept written twice, renamed):
#   limit      the limit: 0, a set of files without a row holds no concept group
#   concepts   <file>|<file>..., the members of every group spanning exactly those files
# A row may only fall (update records it, no trailer); a row added or raised is refused whatever a commit says;
# a pair right as it stands is a dated row of the concept exceptions table. Self-tests, fixtures and vendored code are not read.
"""
HINT = "extract the concept into one function both call (`concept_gate groups` names every pair and why it matches)"
Group = Tuple[str, concept_groups.Group]
Read = Tuple[List[Unit], int]  # a language's units and how many files they came from


def spec_for(registry: config.Config) -> baseline_ratchet.Spec:
    return baseline_ratchet.Spec(
        title="CONCEPT DUPLICATION", tool="concept gate", baseline=registry.setting("concept-baseline"), header=HEADER, hint=HINT,
        update_command="python3 -m ratchets.concept_gate update", held_rows="concept groups", trailers={"Duplication": KINDS},
        held=lambda _: True, unadmitted=KINDS, exceptions=registry.setting("concept-exceptions"))


def languages_of(registry: config.Config) -> List[str]:
    named = registry.setting("concept-languages").split()
    unknown = [language for language in named if language not in LANGUAGES]
    if unknown or not named:
        raise ValueError(f"setting concept-languages: {' '.join(unknown) or '(none)'} is no language of {', '.join(LANGUAGES)}")
    return named


def opted_in(registry: config.Config) -> None:
    """ValueError unless the registry turned the gate on."""
    if not registry.setting("concept-baseline"):
        raise ValueError("no `setting concept-baseline` in the registry: the concept gate is off (opt in with the setting)")


def js_roots(registry: config.Config) -> List[str]:
    roots = registry.setting("concept-js-roots").split()
    if not roots:
        raise ValueError("concept-languages names js but no `setting concept-js-roots`: the gate would read no JS")
    return roots


def kept(paths: Sequence[str], skip: "re.Pattern[str]", wanted: Callable[[str], bool] = lambda _: True) -> List[str]:
    """The paths wanted and not skipped, each once, sorted."""
    return sorted(p for p in set(paths) if wanted(p) and not skip.search(p))


def units_of_sources(sources: Dict[str, str]) -> List[Unit]:
    return [unit for path, text in sorted(sources.items()) for unit in concept_python.units(path, text)]


def python_read(git: tool_git.Git, checkout: Checkout, skip: "re.Pattern[str]") -> Read:
    sources = py_sources.read_of(git, kept(py_sources.held_paths(git, checkout.registry), skip))
    return units_of_sources(sources), len(sources)


def js_read(git: tool_git.Git, checkout: Checkout, skip: "re.Pattern[str]") -> Read:
    paths = kept(git.lines("ls-files", "--", *js_roots(checkout.registry)), skip, concept_js.is_source)
    return concept_js.units(js_tools.Toolchain.here(), checkout.files, checkout.files.base, paths), len(paths)


READERS: Dict[str, Callable[[tool_git.Git, Checkout, "re.Pattern[str]"], Read]] = {"py": python_read, "js": js_read}


def grouped(reads: Sequence[Tuple[str, Read]]) -> Tuple[List[Group], int]:
    """Every language's groups and how many files were read; ValueError when none was."""
    total = sum(count for _, (_, count) in reads)
    if not total:
        raise ValueError("the concept gate read no source: the roots or concept-skip leave nothing to measure")
    return [(language, group) for language, (units, _) in reads for group in concept_groups.groups(units)], total


def measured_groups(git: tool_git.Git, checkout: Checkout) -> Tuple[List[Group], int]:
    skip = re.compile(checkout.registry.setting("concept-skip"))
    return grouped([(language, READERS[language](git, checkout, skip)) for language in languages_of(checkout.registry)])


def rows_of(found: Sequence[Group]) -> List[gate_run.Row]:
    return [("limit", "concepts", 0.0)] + concept_groups.rows(group for _, group in found)


def rows_text(found: Sequence[Group]) -> str:
    return "".join(f"{kind}\t{key}\t{baseline_ratchet.show(value)}\n" for kind, key, value in rows_of(found))


def groups_text(found: Sequence[Group]) -> str:
    """Each group as one line, the biggest (tokens x members) first."""
    ranked = sorted(found, key=lambda lg: (-lg[1].tokens * len(lg[1].members), lg[1].members[0].file, lg[1].members[0].start))
    return "".join(f"{group.tokens * len(group.members)}\t{len(group.members)}\t{group.tokens}\t{language}\t"
                   f"{' ; '.join(unit.where for unit in group.members)}\t{group.pairs[0].why}\n" for language, group in ranked)


SAYERS: Dict[str, Callable[[Sequence[Group]], str]] = {"rows": rows_text, "groups": groups_text}


def ratchet_of_gate(git: tool_git.Git, checkout: Checkout, args: argparse.Namespace) -> int:
    opted_in(checkout.registry)
    found, read = measured_groups(git, checkout)
    if args.command in SAYERS:
        print(SAYERS[args.command](found), end="")
        return 0
    return gate_run.judge(spec_for(checkout.registry), rows_of(found), {SCANNED: read}, args.command, args.range, checkout)


def main(argv: List[str]) -> int:
    commands = ("check", "update", "rows", "groups")
    return gate_run.run_in("concept gate", gate_run.arguments(__doc__, argv, commands, False), ratchet_of_gate)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
