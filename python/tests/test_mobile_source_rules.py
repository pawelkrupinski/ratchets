"""THE SWIFT AND KOTLIN SOURCE RULES (mobile_source_rules.py): for each kind a shape that counts and its twin that does not."""
from __future__ import annotations

import unittest
from typing import List, Set

from ratchets import mobile_source_rules
from ratchets.quality_languages import enabled, mobile_rows
from test_quality_languages import SWIFT_ROW, InMemoryLizard, registry


def count(language: str, kind: str, source: str, generated: Set[int] = frozenset()) -> int:  # type: ignore[assignment]
    return sum(1 for f in mobile_source_rules.findings(language, source, set(generated)) if f.kind == kind)


def parameters(language: str, source: str) -> List[int]:
    return [n for _, n in mobile_source_rules.parameter_counts(language, source, set())]


class SwallowedTest(unittest.TestCase):
    def check(self, language: str, counted: List[str], twins: List[str]) -> None:
        for source in counted:
            self.assertEqual(1, count(language, "swallowed-error", source), source)
        for source in twins:
            self.assertEqual(0, count(language, "swallowed-error", source), source)

    def test_swift(self) -> None:
        self.check("swift", [
            "do { try save() } catch { }\n",
            "do { try save() } catch {\n  // the error does not matter\n  ready = true\n}\n",
            "let x = try? decode(data)\n",
            "let x = (try? decode(data)) ?? fallback\n",
            "guard let x = try? decode(data) else { return nil }\n",
        ], [
            "do { try save() } catch { print(\"save: \\(error)\") }\n",
            "do { try save() } catch { message = \"\\(error.localizedDescription)\" }\n",
            "do { try save() } catch let problem { report.add(problem) }\n",
            "do { try save() } catch { state = .failed }\n",
            "do { try save() } catch { throw Wrapped() }\n",
            "do { try save() } catch is CancellationError { }\n",
            "do { try save() } catch CocoaError.fileNoSuchFile { }\n",
            "try? await Task.sleep(for: .seconds(1))\n",
            "guard let x = try? decode(data) else { return .failure(.unreadable) }\n",
            "// try? decode(data)\nlet s = \"try? x\"\n",
        ])

    def test_kotlin(self) -> None:
        self.check("kotlin", [
            "try { save() } catch (e: Exception) { }\n",
            "try { save() } catch (e: Throwable) {\n  return null\n}\n",
            "try { save() } catch (_: java.lang.RuntimeException) { }\n",
            "try { save() } catch (_: BiometricsChanged) { false } catch (e: Error) { false }\n",
            "val x = runCatching { decode(s) }.getOrNull()\n",
            "val x = runCatching { decode(s) }\n    .map { it.id }\n    .getOrDefault(0)\n",
            "val x = runCatching { decode(s) }.getOrElse { false }\n",
        ], [
            "try { save() } catch (e: Exception) { Log.w(TAG, \"save\", e) }\n",
            "try { save() } catch (e: Exception) { lastReason = e.message }\n",
            "try { save() } catch (e: CancellationException) { }\n",
            "try { save() } catch (_: BiometricsChanged) { false }\n",
            "try { save() } catch (_: IOException) { }\n",
            "try { save() } catch (_: SerializationException) { null }\n",
            "try { load() } catch (_: ApiError) { emptyMap() }\n",
            "try { save() } catch (_: IOException) { throw Wrapped() }\n",
            "try { sign() } catch (_: SignInFailure) { Result.NotCompleted }\n",
            "val x = runCatching { decode(s) }.onFailure { log(it) }.getOrNull()\n",
            "val x = runCatching { decode(s) }.getOrElse { Result.failure(it) }\n",
            "val x = runCatching { decode(s) }.getOrThrow()\n",
        ])


class ErrorFamilyTest(unittest.TestCase):
    SOURCES = ["sealed class ApiError(message: String) : Exception(message) {\n  class Refused : ApiError(\"no\")\n}\n",
               "sealed class Screen : Any()\nclass BiometricsChanged : Exception()\n"]

    def test_the_sealed_exceptions_of_every_file_are_the_family_roots(self) -> None:
        self.assertEqual(frozenset({"ApiError"}), mobile_source_rules.exception_families(self.SOURCES))

    def test_a_catch_of_a_family_root_is_a_catch_all_and_one_of_its_cases_is_not(self) -> None:
        families = mobile_source_rules.exception_families(self.SOURCES)
        for source, count_of in (("try { load() } catch (_: ApiError) { emptyMap() }\n", 1),
                                 ("try { load() } catch (_: ApiError.Refused) { emptyMap() }\n", 0),
                                 ("try { load() } catch (_: BiometricsChanged) { false }\n", 0)):
            found = mobile_source_rules.findings("kotlin", source, set(), families)
            self.assertEqual(count_of, len([f for f in found if f.kind == "swallowed-error"]), source)


class PartialTest(unittest.TestCase):
    def test_kotlin(self) -> None:
        for source in ("val x = y!!\n", "val x = f()!!.id\n", "val x = y as String\n", "val x = list.first()\n",
                       "val x = list.last()\n", "val x = list.first(/* the newest */)\n", "val x = list.single()\n", "val x = list.reduce { a, b -> a + b }\n"):
            self.assertEqual(1, count("kotlin", "partial-call", source), source)
        for source in ("val x = y as? String\n", "if (a != b) {}\n", "if (!!flag) {}\n", "val x = list.firstOrNull()\n",
                       "val x = list.first { it > 0 }\n", "val x = query.first(\"id\")\n", "val x = query.first(key)\n",
                       "import a.b as c\n", "// y!!\nval s = \"y!! as String\"\n"):
            self.assertEqual(0, count("kotlin", "partial-call", source), source)

    def test_swift(self) -> None:
        for source in ("let x = y!\n", "let x = url(a)!.path\n", "let x = a[0]!\n", "let x = try! decode(d)\n", "let x = y as! View\n",
                       "fatalError(\"no\")\n", "precondition(n > 0)\n"):
            self.assertEqual(1, count("swift", "partial-call", source), source)
        for source in ("if a != b {}\n", "if !done {}\n", "let x = y as? View\n", "@IBOutlet var label: UILabel!\n",
                       "func make() -> View! {}\n", "// y!\nlet s = \"wow!\"\n"):
            self.assertEqual(0, count("swift", "partial-call", source), source)


class FlowFirstTest(unittest.TestCase):
    FLOW = "import kotlinx.coroutines.flow.first\n"

    def test_a_flows_first_is_no_partial_call_where_the_file_imports_it(self) -> None:
        self.assertEqual(0, count("kotlin", "partial-call", self.FLOW + "suspend fun read() = store.data.first()\n"))

    def test_a_collections_first_still_counts_without_the_import_and_the_others_with_it(self) -> None:
        for source in ("val a = items.first()\n", "import kotlinx.coroutines.flow.map\nval a = items.first()\n",
                       "// import kotlinx.coroutines.flow.first\nval a = items.first()\n",
                       self.FLOW + "val a = items.last()\n", self.FLOW + "val a = items.single()\n", self.FLOW + "val a = x!!\n"):
            self.assertEqual(1, count("kotlin", "partial-call", source), source)


class StringIdTest(unittest.TestCase):
    def test_kotlin(self) -> None:
        for source in ("fun open(walletId: String) {}\n", "class Screen(val clientId: Long)\n", "fun f(txIds: List<String>) {}\n",
                       "class Store {\n  var walletId: String? = null\n}\n",
                       "data class Reply(val walletId: WalletId) {\n  fun f(txId: String) {}\n}\n"):
            self.assertEqual(1, count("kotlin", "string-id", source), source)
        for source in ("fun open(walletId: WalletId) {}\n", "fun open(id: String, valid: String) {}\n", "fun f(testId: String) {}\n",
                       "data class WalletView(val walletId: String)\n", "@Serializable\ndata class Wallet(val walletId: String)\n",
                       "data class WalletRow(\n    val walletId: String,\n    val txId: String,\n)\n"):
            self.assertEqual(0, count("kotlin", "string-id", source), source)

    def test_swift(self) -> None:
        for source in ("func open(walletId: String) {}\n", "struct Screen {\n  let clientIds: [String]\n}\n",
                       "struct Wallet: Codable {\n  func open(walletId: String) {}\n}\n"):
            self.assertEqual(1, count("swift", "string-id", source), source)
        for source in ("struct Wallet: Codable {\n  let walletId: String\n}\n", "struct SendRequest {\n  let walletId: String\n}\n",
                       "open(walletId: String(describing: x))\n", "func open(walletId: Wallet.ID) {}\n"):
            self.assertEqual(0, count("swift", "string-id", source), source)

    def test_a_generated_line_holds_no_finding(self) -> None:
        self.assertEqual(0, count("swift", "string-id", "func open(walletId: String) {}\n", {1}))


class ProductionSourceTest(unittest.TestCase):
    UNSHIPPED = ("android/app/src/test/java/a/Wire.kt", "android/app/src/androidTest/java/a/Wire.kt",
                 "android/kit/src/testFixtures/kotlin/Fake.kt", "android/app/src/sharedTest/java/a/Scenario.kt", "android/WireTest.kt",
                 "android/app/src/debug/java/a/FakeSignIn.kt", "ios/Tests/CoreTests/Money.swift", "ios/AppUITests/Mock.swift",
                 "ios/KitTestSupport/Stub.swift", "ios/MoneyTests.swift")
    PRODUCTION = ("android/app/src/main/java/a/testing/Wire.kt", "android/app/src/latest/java/a/Wire.kt",
                  "android/app/src/release/java/a/Hooks.kt", "ios/App/SelfTest.swift", "ios/App/Contests/Vote.swift",
                  "ios/App/Debug/Panel.swift", "ios/App/Testimony.swift")

    def test_test_and_debug_sources_are_told_by_their_path(self) -> None:
        self.assertEqual([], [p for p in self.UNSHIPPED if mobile_source_rules.is_production_source(p, "struct A {}\n")])
        self.assertEqual(list(self.PRODUCTION), [p for p in self.PRODUCTION if mobile_source_rules.is_production_source(p, "struct A {}\n")])

    def test_a_swift_file_wholly_inside_if_debug_is_no_production(self) -> None:
        shipped = {name: mobile_source_rules.is_production_source("ios/App/A.swift", text) for name, text in (
            ("wrapped", "// the hooks\n#if DEBUG\nimport UIKit\n#if os(iOS)\nstruct A {}\n#else\nstruct B {}\n#endif\n#endif // DEBUG\n"),
            ("one declaration outside", "#if DEBUG\nstruct A {}\n#endif\nstruct B {}\n"),
            ("one before", "let b = 1\n#if DEBUG\nstruct A {}\n#endif\n"),
            ("an else branch", "#if DEBUG\nstruct A {}\n#else\nstruct B {}\n#endif\n"),
            ("an elseif branch", "#if DEBUG\nstruct A {}\n#elseif os(macOS)\nstruct B {}\n#endif\n"),
            ("not debug", "#if !DEBUG\nstruct A {}\n#endif\n"),
            ("two blocks", "#if DEBUG\nstruct A {}\n#endif\n#if DEBUG\nstruct B {}\n#endif\n"))}
        self.assertEqual({"wrapped": False, "one declaration outside": True, "one before": True, "an else branch": True,
                          "an elseif branch": True, "not debug": True, "two blocks": True}, shipped)

    def test_the_source_rules_hold_production_sources_alone_and_the_older_kinds_every_source(self) -> None:
        row = enabled(registry(SWIFT_ROW))["swift"]
        source = "func open(a: Int, b: Int, c: Int, d: Int, e: Int, f: Int, walletId: String) {\n  let x = y!\n}\n"
        kinds = {path: {r[0] for r in mobile_rows(row, InMemoryLizard(), {path: source}) if r[1].startswith(path)}
                 for path in ("ios/App/A.swift", "ios/Tests/A.swift")}
        self.assertLessEqual({"string-id", "partial-call", "parameters", "file-lines"}, kinds["ios/App/A.swift"])
        self.assertEqual({"file-lines"}, kinds["ios/Tests/A.swift"])


class ParametersTest(unittest.TestCase):
    def test_a_functions_parameters_are_counted_and_an_overrides_are_not(self) -> None:
        seven = "a: Int, b: Int, c: Int, d: Int, e: (Int, Int) -> Unit, f: Map<String, Int>, g: Int = 1"
        self.assertEqual([7], parameters("kotlin", f"fun f({seven}) {{}}\n"))
        self.assertEqual([], parameters("kotlin", f"override fun f({seven}) {{}}\n"))
        self.assertEqual([7], parameters("swift", "init(a: Int, b: Int, c: Int, d: Int, e: (Int, Int) -> Void, f: [Int: Int], g: Int) {}\n"))


if __name__ == "__main__":
    unittest.main()
