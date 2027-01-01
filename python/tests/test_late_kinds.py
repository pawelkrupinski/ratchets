"""THE SOURCE-RULE KINDS joining the file-level gates: a mobile language's rows and limits, and a baseline recorded before a kind
existed (no `limit` row of it), which `check` leaves until `update` opts it in."""
from __future__ import annotations

import unittest

from ratchets import quality_languages as ql
from scratch_git import commit_all
from test_quality_languages import LIMITS, SWIFT_ROW, InMemoryLizard, JsGateFixture, registry


class MobileSourceRowTest(unittest.TestCase):
    def test_a_mobile_languages_rows_hold_the_source_rules_and_its_limits(self) -> None:
        row = ql.enabled(registry(SWIFT_ROW))["swift"]
        source = "func open(a: Int, b: Int, c: Int, d: Int, e: Int, f: Int, walletId: String) {\n  let x = y!\n}\n"
        rows = ql.mobile_rows(row, InMemoryLizard(), {"ios/App/A.swift": source})
        self.assertIn(("string-id", "ios/App/A.swift", 1), rows)
        self.assertIn(("partial-call", "ios/App/A.swift", 1), rows)
        self.assertIn(("parameters", "ios/App/A.swift:open", 7), rows)
        limits = ql.limits_of(lambda kind: 6 if kind == "parameters" else 1, "swift")
        self.assertEqual((0, 0, 0, 6), tuple(limits[k] for k in ("swallowed-error", "partial-call", "string-id", "parameters")))
        self.assertNotIn("parameters", ql.limits_of(lambda kind: 1, "nix"))


class LateKindCase(JsGateFixture):
    """A baseline recorded before a kind existed (no `limit` row of it): `check` leaves the kind until `update` opts it in."""

    NOW = LIMITS + "swallowed-error\tweb/src/a.js\t2\n"

    def record_as_before(self) -> None:
        """The baseline the release before wrote: every kind of it, none of the source-rule kinds."""
        self.assertEqual(0, self.gate("update", LIMITS)[0])
        self.record_as_before_text()

    def record_as_before_text(self) -> None:
        new = ("swallowed-error", "partial-call", "string-id", "parameters")
        kept = [line for line in self.text("quality/js.tsv").splitlines(True) if not line.startswith(tuple(f"limit\t{kind}\t" for kind in new))]
        self.write("quality/js.tsv", "".join(kept))

    def test_check_holds_a_new_kind_only_once_update_has_recorded_its_limit_row(self) -> None:
        self.record_as_before()
        code, said, _ = self.gate("check", self.NOW)
        self.assertEqual(0, code, said)
        self.assertIn("not held yet", said)
        self.assertIn("swallowed-error", said)
        code, said, _ = self.gate("update", self.NOW)
        self.assertEqual(0, code, said)
        self.assertEqual(0, self.gate("check", self.NOW)[0])
        code, said, _ = self.gate("check", self.NOW.replace("a.js\t2", "a.js\t3"))
        self.assertEqual(1, code, said)
        self.assertIn("swallowed-error web/src/a.js", said)

    def test_a_push_may_not_drop_an_opted_in_kinds_limit_row(self) -> None:
        self.assertEqual(0, self.gate("update", self.NOW)[0])
        commit_all(self.repo, "opt in")
        self.record_as_before_text()
        commit_all(self.repo, "drop the kinds")
        code, said, _ = self.gate("check", self.NOW, ranges=["HEAD~1..HEAD"])
        self.assertEqual(1, code, said)
        self.assertIn("DROPPED A KIND", said)


if __name__ == "__main__":
    unittest.main()
