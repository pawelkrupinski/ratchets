"""THE SWIFT AND KOTLIN FLAG, DURATION, SUPPRESSION AND HAND-JSON RULES (mobile_flag_rules.py, mobile_usage_rules.py): for each
kind a shape that counts and its twin that does not."""
from __future__ import annotations

import unittest
from typing import List

from ratchets import mobile_source_rules
from ratchets.quality_languages import enabled, mobile_rows
from test_quality_languages import SWIFT_ROW, InMemoryLizard, registry


class KindTest(unittest.TestCase):
    def check(self, language: str, kind: str, counted: List[str], twins: List[str]) -> None:
        for source, want in [(source, 1) for source in counted] + [(source, 0) for source in twins]:
            found = mobile_source_rules.findings(language, source, set())
            self.assertEqual(want, len([f for f in found if f.kind == kind]), source)


class BooleanParameterTest(KindTest):
    def test_kotlin(self) -> None:
        self.check("kotlin", "boolean-parameter", [
            "fun open(all: Boolean) {}\n", "fun open(n: Int, all: Boolean? = null) {}\n", "class Screen(val live: Boolean)\n",
            "data class Row(val live: Boolean) {\n  val title = if (live) 1 else 2\n}\n",
        ], [
            "private fun open(all: Boolean) {}\n", "override fun open(all: Boolean) {}\n",
            "@Composable\nfun Screen(enabled: Boolean) {}\n", "@Composable\nprivate fun Row(on: Boolean) {}\n",
            "data class Row(val live: Boolean)\n", "class Screen private constructor(val live: Boolean)\n",
            "fun open(done: (Boolean) -> Unit) {}\n", "fun outer() {\n  fun inner(on: Boolean) {}\n}\n",
        ])

    def test_swift(self) -> None:
        self.check("swift", "boolean-parameter", [
            "func open(all: Bool) {}\n", "init(_ live: Bool = false) {}\n", "func open(flag: inout Bool?) {}\n",
        ], [
            "private func open(all: Bool) {}\n", "override func open(all: Bool) {}\n", "struct Row: View {\n  var live: Bool\n}\n",
            "func open(done: (Bool) -> Void) {}\n",
        ])

    def test_the_finding_is_keyed_by_its_function(self) -> None:
        found = mobile_source_rules.findings("kotlin", "class Wallet {\n  fun open(all: Boolean) {}\n}\n", set())
        self.assertEqual(["Wallet.open"], [f.key for f in found if f.kind == "boolean-parameter"])


class DefaultBooleanTest(KindTest):
    def test_kotlin(self) -> None:
        self.check("kotlin", "default-boolean", [
            "fun open(all: Boolean = false) {}\n", "private fun open(all: Boolean = off) {}\n", "data class Row(val live: Boolean = true)\n",
        ], ["fun open(all: Boolean) {}\n", "fun open(n: Int = 1) {}\n", "@Composable\nfun Screen(enabled: Boolean = true) {}\n"])

    def test_swift(self) -> None:
        self.check("swift", "default-boolean", ["func open(all: Bool = false) {}\n"],
                   ["func open(all: Bool) {}\n", "struct Row: View {\n  var live: Bool = false\n}\n"])


class SerializablePropertyTest(KindTest):
    """A `@Serializable` class's defaulted Boolean property tolerates a missing JSON field: data, not a flag."""

    DATA = [
        "@Serializable\ndata class Terms(val accepted: Boolean = false) {\n  val label = if (accepted) 1 else 2\n}\n",
        "@Serializable data class Terms(@SerialName(\"ok\") var accepted: Boolean? = null)\n",
    ]
    FLAGS = [
        "data class Terms(val accepted: Boolean = false) {\n  val label = if (accepted) 1 else 2\n}\n",
        "@Serializable\nclass Terms(accepted: Boolean = false)\n",
        "@Serializable\ndata class Terms(val name: String) {\n  fun open(all: Boolean = false) {}\n}\n",
    ]

    def test_a_defaulted_property_of_a_serializable_class_is_no_boolean_default(self) -> None:
        self.check("kotlin", "default-boolean", self.FLAGS, self.DATA)

    def test_nor_a_boolean_parameter_though_the_class_reads_it(self) -> None:
        self.check("kotlin", "boolean-parameter", self.FLAGS, self.DATA)


class MagicDurationTest(KindTest):
    def test_kotlin(self) -> None:
        self.check("kotlin", "magic-duration", [
            "wait(30.seconds)\n", "val x = retry(5.minutes)\n", "val d = Duration.ofSeconds(5).plus(x)\n", "delay(500)\n",
            "withTimeout(5_000) { go() }\n", "client.connectTimeout(10, TimeUnit.SECONDS)\n", "tween(durationMillis = 300)\n",
        ], [
            "val pollEvery = 30.seconds\n", "private const val DELAY_MS = 500L\n", "val d: Duration = Duration.ofSeconds(5)\n",
            "delay(pollEvery)\n", "val s = timeout.seconds\n", "pad(16.dp)\n",
        ])

    def test_swift(self) -> None:
        self.check("swift", "magic-duration", [
            "wait(.seconds(5))\n", "try await Task.sleep(nanoseconds: 1_000_000)\n", "queue.asyncAfter(deadline: .now() + 0.5) {}\n",
            "request.timeoutInterval = 30\n", "withAnimation(.easeInOut(duration: 0.2)) {}\n",
        ], [
            "let pollEvery = Duration.seconds(5)\n", "static let timeout: TimeInterval = 30\n", "wait(pollEvery)\n", "pad(16)\n",
        ])


class SuppressWarningsTest(KindTest):
    def test_kotlin(self) -> None:
        self.check("kotlin", "suppress-warnings", [
            "@Suppress(\"DEPRECATION\")\nfun f() {}\n", "@file:Suppress(\"X\")\n", "@SuppressLint(\"NewApi\")\nfun f() {}\n",
            "//noinspection InflateParams\n",
        ], ["// we do not @Suppress this\n", "val s = \"@Suppress\"\n"])

    def test_swift(self) -> None:
        self.check("swift", "suppress-warnings", [
            "// swiftlint:disable force_cast\n", "final class A: @unchecked Sendable {}\n", "nonisolated(unsafe) var shared = 1\n",
            "@preconcurrency import Foo\n",
        ], ["// swiftlint rules live elsewhere\n", "final class A: Sendable {}\n"])


class HandJsonTest(KindTest):
    def test_kotlin(self) -> None:
        self.check("kotlin", "hand-json", [
            "import org.json.JSONObject\nval x = body.getString(\"id\")\n", "val x = JSONObject(text)\n",
            "val x = element.jsonObject\n", "val x = Json.parseToJsonElement(text)\n",
        ], [
            "val x = prefs.getString(\"id\", null)\n", "val x = intent.getBooleanExtra(\"a\", false)\n",
            "val x = json.decodeFromString<Wallet>(text)\n", "val x = JSONObject().put(\"a\", 1)\n",
            "import kotlinx.serialization.json.Json\nval x = bundle.getString(\"id\")\n",
        ])

    def test_swift_has_no_such_kind(self) -> None:
        self.check("swift", "hand-json", [], ["let x = body[\"id\"] as? String\n"])


class UnshippedSuppressionTest(unittest.TestCase):
    def test_a_source_that_does_not_ship_holds_its_suppressions_alone(self) -> None:
        row = enabled(registry(SWIFT_ROW))["swift"]
        source = "// swiftlint:disable force_unwrapping\nfunc open(all: Bool = false) {\n  let x = y!\n  wait(.seconds(5))\n}\n"
        for path, text in (("ios/Tests/A.swift", source), ("ios/App/A.swift", f"#if DEBUG\n{source}#endif\n")):
            rows = mobile_rows(row, InMemoryLizard(), {path: text})
            self.assertEqual({"suppress-warnings", "file-lines"}, {r[0] for r in rows}, path)


if __name__ == "__main__":
    unittest.main()
