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
from typing import Dict, List, Sequence, Tuple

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


def spec_for(registry: config.Config) -> baseline_ratchet.Spec:
    return baseline_ratchet.Spec(
        title="CONCEPT DUPLICATION", tool="concept gate", baseline=registry.setting("concept-baseline"), header=HEADER, hint=HINT,
        update_command="python3 -m ratchets.concept_gate update", held_rows="concept groups", trailers={"Duplication": KINDS},
        held=lambda _: True, unadmitted=KINDS, exceptions=registry.setting("concept-exceptions"))


def languages_of(checkout: Checkout) -> List[str]:
    named = checkout.registry.setting("concept-languages").split()
    unknown = [language for language in named if language not in LANGUAGES]
    if unknown or not named:
        raise ValueError(f"setting concept-languages: {' '.join(unknown) or '(none)'} is no language of {', '.join(LANGUAGES)}")
    return named


def python_sources(git: tool_git.Git, checkout: Checkout, skip: "re.Pattern[str]") -> Dict[str, str]:
    paths = [path for path in py_sources.held_paths(git, checkout.registry) if not skip.search(path)]
    return py_sources.read_of(git, paths)


def js_paths(git: tool_git.Git, checkout: Checkout, skip: "re.Pattern[str]") -> List[str]:
    roots = checkout.registry.setting("concept-js-roots").split()
    if not roots:
        raise ValueError("concept-languages names js but no `setting concept-js-roots`: the gate would read no JS")
    return sorted(p for p in set(git.lines("ls-files", "--", *roots)) if concept_js.is_source(p) and not skip.search(p))


def measured_groups(git: tool_git.Git, checkout: Checkout) -> Tuple[List[Group], int]:
    """Every language's groups and how many files were read."""
    skip = re.compile(checkout.registry.setting("concept-skip"))
    found: List[Group] = []
    read = 0
    for language in languages_of(checkout):
        if language == "py":
            sources = python_sources(git, checkout, skip)
            units = [unit for path, text in sorted(sources.items()) for unit in concept_python.units(path, text)]
            read += len(sources)
        else:
            paths = js_paths(git, checkout, skip)
            units = concept_js.units(js_tools.Toolchain.here(), checkout.files, checkout.files.base, paths)
            read += len(paths)
        found += [(language, group) for group in concept_groups.groups(units)]
    return found, read


def rows_of(found: Sequence[Group]) -> List[gate_run.Row]:
    return [("limit", "concepts", 0.0)] + concept_groups.rows(group for _, group in found)


def group_lines(found: Sequence[Group]) -> List[str]:
    """Each group as one line, the biggest (tokens x members) first."""
    ranked = sorted(found, key=lambda lg: (-lg[1].tokens * len(lg[1].members), lg[1].members[0].file, lg[1].members[0].start))
    return [f"{group.tokens * len(group.members)}\t{len(group.members)}\t{group.tokens}\t{language}\t"
            f"{' ; '.join(unit.where for unit in group.members)}\t{group.pairs[0].why}" for language, group in ranked]


def ratchet_of_gate(git: tool_git.Git, checkout: Checkout, args: argparse.Namespace) -> int:
    if not checkout.registry.setting("concept-baseline"):
        raise ValueError("no `setting concept-baseline` in the registry: the concept gate is off (opt in with the setting)")
    found, read = measured_groups(git, checkout)
    if not read:
        raise ValueError("the concept gate read no source: the roots or concept-skip leave nothing to measure")
    if args.command == "groups":
        print("".join(line + "\n" for line in group_lines(found)), end="")
        return 0
    rows = rows_of(found)
    if args.command == "rows":
        print("".join(f"{kind}\t{key}\t{baseline_ratchet.show(value)}\n" for kind, key, value in rows), end="")
        return 0
    return gate_run.judge(spec_for(checkout.registry), rows, {SCANNED: read}, args.command, args.range, checkout)


def main(argv: List[str]) -> int:
    return gate_run.run_in("concept gate", gate_run.arguments(__doc__, argv, ("check", "update", "rows", "groups"), False), ratchet_of_gate)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
