"""THE COVERAGE REPORTS the `uncovered` gate reads (uncovered_gate.py): one reader per format, each answering, per source file the
report names, how many of its statements (or lines) no test ran. Three formats, told apart by their content, not their name:

  scoverage.xml   sbt-scoverage's own report (`coverage test coverageReport`): a `<statement source="<absolute path>"
                  invocation-count="N" ignored="false">` for every instrumented statement. A statement is uncovered at
                  invocation-count 0 and not ignored. The root's `statement-count` must equal the statements read (a report cut
                  short is no measure). Checked against a report sbt-scoverage 2.2.0 wrote for a Scala 2.13 project.
  Cobertura XML   `cobertura.xml` of scoverage (`coverageReport` writes it beside) and of coverage.py (`coverage xml`): a
                  `<class filename=...>` holds `<line number hits>`; a line with hits 0 is uncovered, summed over the classes of one
                  file (the class's own `<lines>`: scoverage repeats each inside its `<method>`). The filename is relative to one of the `<sources>` (scoverage's lists a junk `--source` entry: a source that is
                  no absolute path is left out). Checked against coverage.py 7.18 and sbt-scoverage 2.2.0.
  lcov            `SF:<path>` ... `DA:<line>,<hits>` ... `end_of_record` (c8, nyc, istanbul, coverage.py's `coverage lcov`): a `DA`
                  line with hits 0 is uncovered. Checked against coverage.py 7.18's `coverage lcov`.

An `Entry` is a file's candidate paths (absolute, or relative to each place the report may be relative to, best first) and its
uncovered count. A report that is none of the three, or is malformed, is a ValueError naming it (could not measure)."""
from __future__ import annotations

import os
import re
import xml.etree.ElementTree as xml
from collections import Counter
from dataclasses import dataclass
from typing import Callable, Dict, List, Tuple


@dataclass(frozen=True)
class Entry:
    candidates: Tuple[str, ...]   # where the file may be: absolute paths, or paths relative to the report's place
    uncovered: int


def is_absolute(path: str) -> bool:
    return os.path.isabs(path)


def scoverage_entries(root: xml.Element) -> List[Entry]:
    """The files of a scoverage.xml with their uncovered statements; ValueError when its statement count disagrees with the
    statements present."""
    uncovered: Counter[str] = Counter()
    seen = 0
    for statement in root.iter("statement"):
        source = statement.get("source")
        if not source:
            raise ValueError("a <statement> without a `source`")
        seen += 1
        uncovered[source] += 0
        if statement.get("ignored") != "true" and statement.get("invocation-count", "") == "0":
            uncovered[source] += 1
    declared = root.get("statement-count")
    if declared is not None and declared.isdigit() and int(declared) != seen:
        raise ValueError(f"the report declares statement-count {declared} but holds {seen} statements: cut short")
    return [Entry((source,), count) for source, count in sorted(uncovered.items())]


def cobertura_sources(root: xml.Element) -> List[str]:
    """The `<sources>` of a Cobertura report that are absolute paths (scoverage lists a `--source` flag among them)."""
    return [(s.text or "").strip() for s in root.iter("source") if is_absolute((s.text or "").strip())]


def cobertura_entries(root: xml.Element) -> List[Entry]:
    """The files of a Cobertura report with their lines of hits 0, the classes of one file summed."""
    sources = cobertura_sources(root)
    uncovered: Counter[str] = Counter()
    for owner in root.iter("class"):
        filename = owner.get("filename")
        if not filename:
            raise ValueError("a <class> without a `filename`")
        uncovered[filename] += 0
        uncovered[filename] += sum(1 for line in owner.findall("lines/line") if line.get("hits") == "0")
    return [Entry(tuple(os.path.join(source, name) for source in sources) + (name,), count) for name, count in sorted(uncovered.items())]


def xml_entries(text: str) -> List[Entry]:
    root = xml.fromstring(text)
    readers: Dict[str, Callable[[xml.Element], List[Entry]]] = {"scoverage": scoverage_entries, "coverage": cobertura_entries}
    if root.tag not in readers:
        raise ValueError(f"an XML report whose root is <{root.tag}>: not scoverage's (<scoverage>) nor Cobertura's (<coverage>)")
    return readers[root.tag](root)


DA = re.compile(r"DA:\d+,(-?\d+)")


def lcov_entries(text: str) -> List[Entry]:
    """The files of an lcov report with their `DA` lines of hits 0."""
    entries: List[Entry] = []
    current, count = "", 0
    for line in text.splitlines():
        if line.startswith("SF:"):
            current, count = line[3:].strip(), 0
        elif line.startswith("DA:"):
            found = DA.match(line)
            if not found or not current:
                raise ValueError(f"an lcov line that is no DA of a file: {line!r}")
            count += found.group(1) == "0"
        elif line.strip() == "end_of_record":
            if current:
                entries.append(Entry((current,), count))
            current = ""
    if current:
        raise ValueError(f"lcov: the record of {current} has no end_of_record: cut short")
    return entries


def entries_of(text: str) -> List[Entry]:
    """The files of one coverage report, its format read from its content. ValueError for a report that is none of the three
    formats or is malformed."""
    head = text.lstrip()[:200]
    if head.startswith("<"):
        try:
            return xml_entries(text)
        except xml.ParseError as e:
            raise ValueError(f"unreadable XML: {e}") from None
    if head.startswith(("SF:", "TN:")):
        return lcov_entries(text)
    raise ValueError("not an scoverage.xml, a Cobertura XML or an lcov report")
