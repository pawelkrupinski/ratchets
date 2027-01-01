"""THE SOURCE-RULE KINDS of the file-level quality gates (JS/TS: node/js-quality/source_rules.js; Swift and Kotlin:
mobile_source_rules.py): what each counts, per source FILE, limit 0, and the trailer each sits under. `parameters` is per function,
held to the design rules' limit."""
from __future__ import annotations

from typing import Dict, Tuple

PER_FILE: Tuple[str, ...] = ("swallowed-error", "partial-call", "string-id")
TRAILERS: Dict[str, Tuple[str, ...]] = {"Complexity": ("parameters",), "Design": PER_FILE}
# The kinds added after consumers recorded their baselines: held once the baseline has the kind's `limit` row, which `update`
# writes (baseline_ratchet.Spec.late_kinds).
LATE: Tuple[str, ...] = PER_FILE + ("parameters",)
