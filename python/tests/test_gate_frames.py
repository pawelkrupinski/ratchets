#!/usr/bin/env python3
"""gate_frames: every gate's frame recognises the frame lines that gate prints through the engine, under a consumer's registry
(other baselines, tables and admission sentences than the default one the frames are built from); no other gate's
header or summary matches them."""
from __future__ import annotations

import contextlib
import dataclasses
import io
import unittest
from typing import Callable, List, Tuple

from ratchets import baseline_ratchet, config, design_check, file_quality, frame_text, gate_frames, js_quality, jvm_gate, py_quality
from ratchets import concept_gate, mutants_gate, parity, py_types, quality_languages, redundant_tests_gate, report_gate, scala_warnings, shell_gate, uncovered_gate

CONSUMER = config.parse("".join(f"setting\t{name}\t{value}\n" for name, value in (
    ("design-unadmitted", "none"), ("quality-unadmitted", "none"), ("quality-language-unadmitted", "all"),
    ("design-baseline", "tools/quality/design.tsv"), ("quality-baseline", "tools/quality/py.tsv"),
    ("quality-exceptions", "tools/quality/kept.tsv"), ("pyright-baseline", "tools/types.tsv"), ("shell-baseline", "tools/shell.tsv"),
    ("concept-baseline", "tools/concepts.tsv"),
    ("jvm-quality-baseline", "tools/jvm-q.tsv"), ("jvm-coupling-baseline", "tools/jvm-c.tsv"))))


def consumer_specs() -> List[baseline_ratchet.Spec]:
    language = quality_languages.language_row
    return [design_check.spec_for(CONSUMER), py_quality.spec_for(CONSUMER, True, frozenset({"a.py"})), py_types.spec_for(CONSUMER),
            scala_warnings.spec_for(CONSUMER), shell_gate.spec_for(CONSUMER), report_gate.spec_for(CONSUMER, uncovered_gate.MEASURE),
            report_gate.spec_for(CONSUMER, mutants_gate.MEASURE), report_gate.spec_for(CONSUMER, redundant_tests_gate.MEASURE), concept_gate.spec_for(CONSUMER, lambda: concept_gate.V0390_LANGUAGES),
            *(file_quality.spec_for(CONSUMER, language(name, "baseline=tools/x.tsv")) for name in quality_languages.FILE_LANGUAGES),
            js_quality.spec_for(CONSUMER, language("js", "baseline=tools/js.tsv"), ()),
            *(jvm_gate.spec_for(CONSUMER, name, title, ()) for name, title in jvm_gate.MEASURES)]


def said(print_lines: Callable[[], object]) -> List[str]:
    """What the engine printed, as a verdict reads it (an empty line dropped), its row items left out."""
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        print_lines()
    return [line for line in parity.Verdict.of(0, out.getvalue(), "").lines if not line.startswith(frame_text.ITEM)]


def printed(spec: baseline_ratchet.Spec) -> Tuple[str, List[List[str]]]:
    """The frame the engine prints for the spec: its summary, and each row block's header with the advice under it (a spec
    with no strict hint prints an empty one, which a verdict drops; the fall lock prints none)."""
    row = ["effect a.py:f: 3, past its baseline 2"]
    summary = frame_text.SUMMARY.format(tool=spec.tool, baseline=spec.baseline, held=12, held_rows=spec.held_rows)
    blocks = [said(lambda h=header, a=advice: baseline_ratchet.say_lines(h, row, a)) for header, advice in (
        (frame_text.GREW_PAST.format(title=spec.title, baseline=spec.baseline), spec.hint),
        (frame_text.PAST_A_LIMIT.format(title=spec.title), spec.strict_hint),
        (frame_text.EXCEPTION_ROWS.format(title=spec.title, exceptions=spec.exceptions or "t.tsv"), frame_text.EXCEPTION_ROWS_HINT))]
    falls = said(lambda: baseline_ratchet.refused_falls(spec.title, spec.baseline, spec.update_command, ["effect a.py:f 3 -> 2"]))
    return summary, blocks + [falls]


def update_printed(spec: baseline_ratchet.Spec) -> Tuple[str, List[str]]:
    """What the engine's update says around rows for the spec: the line it says when it wrote the baseline, and the headers
    over the rises it recorded (say_rises, as the engine prints it) and refused to record."""
    out = io.StringIO()
    with contextlib.redirect_stderr(out):
        baseline_ratchet.say_rises(spec.tool, spec.baseline, ["effect a.py:f 2 -> 3"])
    recorded = [line for line in out.getvalue().splitlines() if not line.startswith(frame_text.ITEM)]
    refused = frame_text.REFUSED_RISE.format(tool=spec.tool, kinds=", ".join(spec.unadmitted or ("effect",)))
    return frame_text.WROTE.format(tool=spec.tool, baseline=spec.baseline), [*recorded, refused]


class GateFramesTest(unittest.TestCase):
    def test_there_is_a_frame_per_gate_in_the_gates_order(self) -> None:
        frames = gate_frames.frames()
        self.assertEqual([spec.title for spec in consumer_specs()], [f.title for f in frames])
        self.assertEqual(len(frames), len({f.title for f in frames}), "two gates share a title: a row's gate is ambiguous")

    def test_only_the_gates_own_frame_sums_or_heads_what_it_prints(self) -> None:
        frames = gate_frames.frames()
        for spec in consumer_specs():
            summary, blocks = printed(spec)
            self.assertEqual([spec.title], [f.title for f in frames if f.sums(summary)], summary)
            for header in (block[0] for block in blocks):
                self.assertEqual([spec.title], [f.title for f in frames if f.heads(header)], header)

    def test_only_the_gates_own_frame_sums_or_heads_what_its_update_says(self) -> None:
        frames = gate_frames.frames()
        for spec in consumer_specs():
            wrote, headers = update_printed(spec)
            self.assertEqual(2, len(headers), headers)
            self.assertEqual([spec.title], [f.title for f in frames if f.sums(wrote)], wrote)
            for header in headers:
                self.assertEqual([spec.title], [f.title for f in frames if f.heads(header)], header)

    def test_the_gates_own_frame_advises_each_advice_it_prints(self) -> None:
        for spec, own in zip(consumer_specs(), gate_frames.frames()):
            _summary, blocks = printed(spec)
            self.assertEqual([2, 2 if spec.strict_hint else 1, 2, 1], [len(block) for block in blocks], blocks)
            advice = [line for block in blocks for line in block[1:]]
            self.assertEqual([], [line for line in advice if not own.advises(line)], spec.title)

    def test_a_header_heads_rows_and_the_summary_and_advice_do_not(self) -> None:
        design = next(f for f in gate_frames.frames() if f.title == "DESIGN RULES")
        spec = design_check.spec_for(CONSUMER)
        self.assertTrue(design.heads(frame_text.GREW_PAST.format(title=spec.title, baseline=spec.baseline)))
        self.assertFalse(design.heads(f"  {spec.hint}"))
        self.assertFalse(design.heads(frame_text.SUMMARY.format(tool=spec.tool, baseline=spec.baseline, held=0, held_rows=spec.held_rows)))

    def test_text_the_gate_does_not_print_is_no_frame(self) -> None:
        design = next(f for f in gate_frames.frames() if f.title == "DESIGN RULES")
        spec = dataclasses.replace(design_check.spec_for(CONSUMER), baseline="d.tsv")
        for line in ("design rules: within d.tsv (many rows past a general rule)", "DESIGN RULES GREW past d.tsv: and more",
                     f"  {spec.hint} Also this.", "  Rename it.", f"{spec.hint}", "DESIGN RULES GREW past a b.tsv:"):
            self.assertFalse(design.heads(line) or design.sums(line) or design.advises(line), line)


if __name__ == "__main__":
    unittest.main()
