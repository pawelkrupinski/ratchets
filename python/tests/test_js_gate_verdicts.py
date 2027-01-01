"""The JS/TS gate's verdicts (movies' js_quality_ratchet_test.py, ported when its ratchet was replaced by this one), over a fixed report
and a scratch repository's history: a production row past its baseline row fails, and so does a row-less production key past its kind's
limit and a measure whose limit rose past the baseline's; a row of a test or a script (outside the areas file's paths) is never held;
a fall is refused until `update` records it (tests' rows left out); a baseline grown in a range is refused whatever trailer the commit
carries; a family only falls; a dated row of the quality exceptions table admits a key up to its limit."""
from __future__ import annotations

import contextlib
import io
import os
from typing import Optional, Tuple

from ratchets import js_quality
from scratch_git import ScratchRepositoryCase, entered_checkout, scratch_git
from test_quality_languages import FakeToolchain

BASELINE = "quality/js.tsv"
EXCEPTIONS = "quality/quality-exceptions.tsv"
WEB = "web/src/main/assets/js"
DASH = "infra/version-dashboard/src"
REGISTRY = "".join(line + "\n" for line in (
    "setting\tdesign-rules\tdesign-rules.tsv", f"setting\tquality-exceptions\t{EXCEPTIONS}",
    f"table\t{EXCEPTIONS}\ttrailers=Complexity:cognitive,cyclomatic,inner-defs|Length:method-lines,file-lines|Duplication:copies|Coupling:cycle;limited=yes",
    f"quality-language\tjs\tareas=areas.tsv;baseline={BASELINE}"))
AREAS = f"web-js\tglobals\t{WEB}\nversion-dashboard\timports\t{DASH}\n"
ROWS = f"""# a comment
limit\tcognitive\t10
limit\tcyclomatic\t10
limit\tinner-defs\t2
limit\tmethod-lines\t50
limit\tfile-lines\t500
limit\tcopies\t0
limit\tclone-tokens\t50
limit\tcycle\t0
limit\tparameters\t6
limit\tswallowed-error\t0
limit\tpartial-call\t0
limit\tstring-id\t0
limit\tboolean-parameter\t0
limit\tdefault-boolean\t0
limit\tmagic-duration\t0
limit\tsuppress-warnings\t0
limit\tloop-query\t0
limit\thand-json\t0
limit\tfamily\t20
limit\tfamily-clones\t0
limit\tfamily-concepts\t0
limit\tfamily-bypass\t0
limit\tfamily-over-limit\t0
limit\tfamily-drift\t0
cognitive\t{WEB}/a.js:render\t15
method-lines\t{DASH}/server.ts:main\t81
file-lines\t{WEB}/a.js\t578
copies\t{WEB}/a.js\t2
cycle\t{WEB}/a.js|{WEB}/b.js\t2
"""
TEST_ROWS = ("method-lines\tpage-tests-playwright/tests/x.spec.ts:test.describe('x') callback\t300\n"
             "cognitive\tscripts/js-quality/report.js:overLimitRows\t30\n"
             "copies\tinfra/version-dashboard/test/a.test.ts\t4\n")


def rows(*extra: str, drop: Tuple[str, ...] = ()) -> str:
    kept = [line for line in ROWS.splitlines() if not any(line.startswith(d) for d in drop)]
    return "\n".join(kept + list(extra)) + "\n"


class JsGateVerdictsCase(ScratchRepositoryCase):
    def setUp(self) -> None:
        super().setUp()
        self.old_cwd = os.getcwd()
        self.addCleanup(os.chdir, self.old_cwd)
        self.commit({"ratchets.tsv": REGISTRY, "design-rules.tsv": "", EXCEPTIONS: "", "areas.tsv": AREAS}, "start")
        self.base = self.commit({BASELINE: ROWS}, "base")

    def run_gate(self, command: str, report: str, rng: Optional[str] = None) -> Tuple[int, str]:
        files, git, checkout = entered_checkout(self.repo)
        said = io.StringIO()
        with contextlib.redirect_stderr(said), contextlib.redirect_stdout(said):
            code = js_quality.ratchet_of_gate(git, checkout, command, [rng] if rng else [], lambda: FakeToolchain(files, report))
        return code, said.getvalue()

    def assert_fails(self, report: str, *said: str, rng: Optional[str] = None) -> None:
        code, out = self.run_gate("check", report, rng)
        self.assertEqual(1, code, out)
        for text in said:
            self.assertIn(text, out)

    def assert_passes(self, report: str, rng: Optional[str] = None) -> str:
        code, out = self.run_gate("check", report, rng)
        self.assertEqual(0, code, out)
        return out

    def assert_only_unrecorded(self, report: str, *said: str) -> None:
        """Refused by THE FALL LOCK alone: within every row, but a fall or a re-key the baseline does not record yet."""
        code, out = self.run_gate("check", report)
        self.assertEqual(1, code, out)
        self.assertIn("UNRECORDED", out)
        for refusal in ("GREW", "past the limit", "past its", "ADMITS", "REFUSED"):
            self.assertNotIn(refusal, out)
        for text in said:
            self.assertIn(text, out)

    def baseline(self) -> str:
        with open(os.path.join(self.repo, BASELINE), encoding="utf-8") as handle:
            return handle.read()

    # ---- the measured rows against the baseline ----

    def test_the_baseline_itself_passes(self) -> None:
        self.assertIn("js quality: within", self.assert_passes(ROWS))

    def test_a_new_function_over_a_limit_fails(self) -> None:
        self.assert_fails(rows(f"cyclomatic\t{WEB}/c.js:filter\t12"),
                          f"cyclomatic {WEB}/c.js:filter: 12, past the limit 10 (no baseline row)")

    def test_a_new_dashboard_function_over_a_limit_fails(self) -> None:
        self.assert_fails(rows(f"inner-defs\t{DASH}/mobile/view.ts:platformBlock\t3"),
                          f"inner-defs {DASH}/mobile/view.ts:platformBlock: 3, past the limit 2")

    def test_a_frozen_row_rising_fails(self) -> None:
        self.assert_fails(rows(f"cognitive\t{WEB}/a.js:render\t16", drop=("cognitive",)),
                          f"cognitive {WEB}/a.js:render: 16, past its baseline 15")

    def test_a_frozen_row_at_its_value_passes(self) -> None:
        self.assert_passes(rows())

    def test_a_new_file_clone_and_cycle_fail(self) -> None:
        self.assert_fails(rows(f"file-lines\t{WEB}/big.js\t501", f"copies\t{WEB}/a.js|{WEB}/c.js\t2", f"cycle\t{WEB}/c.js|{WEB}/d.js\t2"),
                          f"file-lines {WEB}/big.js: 501", f"copies {WEB}/a.js|{WEB}/c.js: 2", f"cycle {WEB}/c.js|{WEB}/d.js: 2")

    def test_a_row_keyed_by_a_production_directory_itself_is_held(self) -> None:
        self.assert_fails(rows(f"cycle\t{WEB}\t2"), f"cycle {WEB}: 2")

    def test_a_clone_set_gaining_a_copy_fails(self) -> None:
        self.assert_fails(rows(f"copies\t{WEB}/a.js\t3", drop=("copies",)), f"copies {WEB}/a.js: 3, past its baseline 2")

    def test_a_measure_whose_limit_rose_fails(self) -> None:
        self.assert_fails(rows("limit\tclone-tokens\t60", drop=("limit\tclone-tokens",)),
                          "the measure's clone-tokens limit 60 is past the baseline's 50")

    def test_a_missing_limit_is_an_error(self) -> None:
        code, out = self.run_gate("check", rows(drop=("limit\tclone-tokens",)))
        self.assertEqual(2, code, out)
        self.assertIn("no `limit<TAB>clone-tokens<TAB>N` row", out)

    def test_a_malformed_row_is_an_error(self) -> None:
        with self.assertRaises(ValueError):  # gate_run.run_in turns it into exit 2, could not measure
            self.run_gate("check", rows("cognitive\tno value"))

    # ---- tests, page tests, Playwright and scripts are reported, never held ----

    def test_rows_of_tests_and_scripts_are_not_gated(self) -> None:
        self.assertIn("5 production rows", self.assert_passes(rows(TEST_ROWS.rstrip("\n"))))

    def test_update_leaves_tests_and_scripts_out_of_the_baseline(self) -> None:
        code, out = self.run_gate("update", rows(TEST_ROWS.rstrip("\n")))
        self.assertEqual(0, code, out)
        for kept_out in ("page-tests-playwright", "overLimitRows", "version-dashboard/test"):
            self.assertNotIn(kept_out, self.baseline())

    # ---- a moved source keeps its rows ----

    def move_a_js(self) -> None:
        """a.js added, then renamed to moved.js by git (content unchanged): the base the rename tests start from."""
        self.commit({f"{WEB}/a.js": "".join(f"const line{i} = {i};\n" for i in range(40))}, "add a.js")
        scratch_git(self.repo, "mv", f"{WEB}/a.js", f"{WEB}/moved.js")
        scratch_git(self.repo, "commit", "-qm", "move a.js")

    def test_a_row_follows_its_file_renamed_at_the_same_value(self) -> None:
        self.move_a_js()
        self.assert_only_unrecorded(rows(f"cognitive\t{WEB}/moved.js:render\t15", drop=("cognitive",)))

    def test_a_renamed_files_row_rising_still_fails(self) -> None:
        self.move_a_js()
        self.assert_fails(rows(f"cognitive\t{WEB}/moved.js:render\t16", drop=("cognitive",)),
                          f"cognitive {WEB}/moved.js:render: 16, past the limit 10 (no baseline row)")

    def test_a_same_named_function_in_a_file_git_never_renamed_is_new(self) -> None:
        self.commit({f"{WEB}/other.js": "const x = 1;\n"}, "an unrelated file")
        self.assert_fails(rows(f"cognitive\t{WEB}/other.js:render\t15", drop=("cognitive",)),
                          f"cognitive {WEB}/other.js:render: 15, past the limit 10 (no baseline row)")

    def test_a_baseline_rekeyed_by_a_rename_needs_no_trailer(self) -> None:
        self.move_a_js()
        moved = rows(f"cognitive\t{WEB}/moved.js:render\t15", drop=("cognitive",))
        head = self.commit({BASELINE: moved}, "the baseline follows the rename")
        self.assert_passes(moved, f"{self.base}..{head}")

    def test_a_baseline_row_raised_in_a_rename_needs_its_trailer(self) -> None:
        self.move_a_js()
        raised = rows(f"cognitive\t{WEB}/moved.js:render\t16", drop=("cognitive",))
        head = self.commit({BASELINE: raised}, "the baseline rises with the rename")
        self.assert_fails(raised, "THE JS/TS QUALITY BASELINE GREW", rng=f"{self.base}..{head}")

    # ---- falls ----

    def test_an_unrecorded_fall_is_refused_and_update_records_it(self) -> None:
        """THE FALL LOCK: a fall the baseline does not record is headroom to creep back -- refused until `update` records it."""
        fell = rows(f"cognitive\t{WEB}/a.js:render\t12", drop=("cognitive",))
        code, out = self.run_gate("check", fell)
        self.assertEqual(1, code, out)
        self.assertIn("UNRECORDED (1 rows)", out)
        self.assertIn(f"cognitive {WEB}/a.js:render 15 -> 12", out)
        code, out = self.run_gate("update", fell)
        self.assertEqual(0, code, out)
        self.assertTrue(self.baseline().startswith("# THE JS/TS QUALITY BASELINE"))
        self.assertIn(f"cognitive\t{WEB}/a.js:render\t12\n", self.baseline())
        self.assertEqual(0, self.run_gate("check", fell)[0])

    def test_a_shrunk_baseline_needs_no_trailer(self) -> None:
        fell = rows(drop=("cognitive",))
        head = self.commit({BASELINE: fell}, "render gets simpler")
        self.assert_passes(fell, f"{self.base}..{head}")

    # ---- a grown baseline and its trailer ----

    def test_a_family_rise_is_refused_whatever_trailer_the_commit_carries(self) -> None:
        family = f"family\t{DASH}/port.ts:Fetch\t30\nfamily-clones\t{DASH}/port.ts:Fetch\t1"
        base = self.commit({BASELINE: rows(family)}, "a frozen family")
        self.assert_fails(rows(family.replace("Fetch\t30", "Fetch\t35")), f"family {DASH}/port.ts:Fetch: 35, past its baseline 30")
        grown = rows(family.replace("Fetch\t1", "Fetch\t2"))
        head = self.commit({BASELINE: grown}, "a second clone\n\nDesign: the two clients' one parser\nDuplication: the two clients' one parser")
        self.assert_fails(grown, "no trailer admits a rise", f"family-clones {DASH}/port.ts:Fetch raised 1 -> 2", rng=f"{base}..{head}")

    def test_every_family_is_frozen_not_only_those_past_the_limit(self) -> None:
        small = f"family\t{DASH}/port.ts:Fetch\t12\nfamily-concepts\t{DASH}/port.ts:Fetch\t1"
        self.assert_fails(rows(small), f"family {DASH}/port.ts:Fetch new at 12", "UNRECORDED")
        self.commit({BASELINE: rows(small)}, "a small family")
        self.assert_passes(rows(small))
        self.assert_fails(rows(small.replace("Fetch\t12", "Fetch\t15")), f"family {DASH}/port.ts:Fetch: 15, past its baseline 12")
        self.assert_fails(rows(small, f"family\t{DASH}/other.ts:Sink\t21"),
                          f"family {DASH}/other.ts:Sink: 21, past the limit 20 (no baseline row)")
        self.assert_fails(rows(), f"family {DASH}/port.ts:Fetch 12 -> within the limit", "UNRECORDED")

    def test_no_trailer_admits_a_new_row(self) -> None:
        for grown, trailer in ((rows(f"cognitive\t{WEB}/c.js:filter\t12"), "Complexity: the URL grammar's one parser"),
                               (rows(f"method-lines\t{WEB}/c.js:build\t60"), "Length: the panel's one template"),
                               (rows(f"cycle\t{WEB}/c.js|{WEB}/d.js\t2"), "Coupling: auth and overlays share one modal")):
            with self.subTest(trailer=trailer):
                before = self.commit({"README": trailer}, "before")
                head = self.commit({BASELINE: grown}, f"a rise\n\n{trailer}")
                self.assert_fails(grown, "THE JS/TS QUALITY BASELINE GREW", "no trailer admits a rise", rng=f"{before}..{head}")
                self.commit({BASELINE: ROWS}, "back")

    def test_a_quality_exception_row_admits_a_new_function_up_to_its_limit(self) -> None:
        table = f"cognitive\t{WEB}/c.js:filter\t2026-12-16\tURL grammar: the one parser of the filter pill's query grammar\t12\n"
        self.commit({EXCEPTIONS: table}, "keep the parser")
        self.assert_passes(rows(f"cognitive\t{WEB}/c.js:filter\t12"))
        self.assert_fails(rows(f"cognitive\t{WEB}/c.js:filter\t13"), "past its exemption's limit 12")

    def test_a_raised_limit_is_growth(self) -> None:
        raised = rows("limit\tmethod-lines\t60", drop=("limit\tmethod-lines",))
        head = self.commit({BASELINE: raised}, "longer functions")
        self.assert_fails(raised, "limit method-lines raised 50 -> 60", rng=f"{self.base}..{head}")

    def test_a_grown_test_row_in_the_baseline_is_no_growth(self) -> None:
        grown = rows(TEST_ROWS.rstrip("\n"))
        head = self.commit({BASELINE: grown}, "a hand-added test row")
        self.assert_passes(grown, f"{self.base}..{head}")
