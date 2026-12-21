"""WHICH PATHS A BUMP'S DIFF TOUCHES THAT A CONSUMER'S GATE CAN RUN, pure: the class table `consumers/bump-classes.tsv`
(`run` = a consumer's measures, verdicts, gates or parity can execute it, `inert` = none can), the drift check that every path
falls in a class, and the verdict of a pin-to-tag diff. An only-`inert` diff lets the bump skip a consumer's `parity` rows; any `run`
path, or a diff that cannot be read, keeps full parity (the safe side). A path no row names is refused: classify it in the table."""
from __future__ import annotations

from dataclasses import dataclass
from fnmatch import fnmatchcase
from typing import List, Optional, Sequence, Tuple

RUN, INERT = "run", "inert"
TREE_MARK = "--tree--"  # the line between the diff's paths and the tag's tree in `bump_host.library_changes`' output
SHOWN = 6  # run paths named in a message


@dataclass(frozen=True)
class Rule:
    kind: str
    pattern: str
    reason: str


@dataclass(frozen=True)
class Judgement:
    """`fast`: the diff touches only inert paths. `run_paths`: what keeps full parity. `unclassified`: paths no row names (exit 2)."""
    fast: bool
    run_paths: Tuple[str, ...]
    unclassified: Tuple[str, ...]
    why: str


def parse_rules(text: str) -> List[Rule]:
    """The table's rows; ValueError on a row without three cells, an unknown class or an empty reason, and on no row at all."""
    rules: List[Rule] = []
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip() or line.startswith("#"):
            continue
        cells = line.split("\t")
        if len(cells) != 3 or cells[0] not in (RUN, INERT) or not all(cell.strip() for cell in cells):
            raise ValueError(f"bump-classes line {number}: want `run|inert<TAB>pattern<TAB>reason`, got {line!r}")
        rules.append(Rule(*cells))
    if not rules:
        raise ValueError("bump-classes names no class (a table that classifies nothing proves nothing)")
    return rules


def class_of(path: str, rules: Sequence[Rule]) -> Optional[Rule]:
    """The first row matching the path, None when none does."""
    return next((rule for rule in rules if fnmatchcase(path, rule.pattern)), None)


def unclassified(paths: Sequence[str], rules: Sequence[Rule]) -> List[str]:
    return sorted({path for path in paths if class_of(path, rules) is None})


def dead_rules(tree: Sequence[str], rules: Sequence[Rule]) -> List[Rule]:
    """Rows that decide no path of the tree (stale after a rename), for the library's own drift check."""
    decided = {class_of(path, rules) for path in tree}
    return [rule for rule in rules if rule not in decided]


def split_changes(output: str) -> Tuple[List[str], List[str]]:
    """(changed paths, the tag's tree paths) of `bump_host.library_changes`' output; ValueError when the mark is missing."""
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    if TREE_MARK not in lines:
        raise ValueError("no tree listing in the library diff output")
    mark = lines.index(TREE_MARK)
    return lines[:mark], lines[mark + 1:]


def judge(changed: Sequence[str], tree: Sequence[str], rules: Sequence[Rule]) -> Judgement:
    """The verdict on a diff: paths unclassified (changed or in the tag's tree) refuse; a diff naming nothing is not judged fast."""
    missing = unclassified([*changed, *tree], rules)
    if missing:
        return Judgement(False, (), tuple(missing), f"{len(missing)} path(s) in no class of consumers/bump-classes.tsv: {', '.join(missing[:SHOWN])}")
    if not changed:
        return Judgement(False, (), (), "the diff names no path (cannot judge it)")
    run = tuple(path for path in changed if (class_of(path, rules) or Rule(RUN, "", "")).kind == RUN)
    if run:
        more = f" (+{len(run) - SHOWN})" if len(run) > SHOWN else ""
        return Judgement(False, run, (), f"{len(run)} of {len(changed)} changed paths are code a gate runs: {', '.join(run[:SHOWN])}{more}")
    return Judgement(True, (), (), f"all {len(changed)} changed paths are code no consumer gate runs")
