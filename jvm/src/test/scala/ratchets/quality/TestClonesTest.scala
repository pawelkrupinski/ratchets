package ratchets.quality

import ratchets.TestRules
import ratchets.quality.CloneSources.{block, source}
import org.scalatest.matchers.should.Matchers
import org.scalatest.wordspec.AnyWordSpec

import java.nio.file.Files

/** The test-clone rows (core standards lane R5, 2026-12-10): which sources are read, and why a row is a file's lines.
  */
class TestClonesTest extends AnyWordSpec with Matchers {

  private def groups(sources: (String, String)*): Seq[Clones.Group] = TestClones.groups(sources)

  "the sources" should {
    "be every module's src/test/scala and common_test's src/main/scala, and no other main source" in {
      val root = Files.createTempDirectory("test-clones")
      def write(path: String): Unit = {
        val file = root.resolve(path)
        Files.createDirectories(file.getParent)
        Files.writeString(file, "object X\n")
      }
      Seq(
        "api/src/test/scala/a/OneTest.scala",
        "api_it/src/test/scala/a/TwoTest.scala",
        "common_test/src/main/scala/a/Kit.scala",
        "api/src/main/scala/a/Production.scala",
        "api/src/test/resources/a/data.json"
      ).foreach(write)
      TestClones.testSources(root, TestRules.Everything).map(_.path) shouldBe
        Seq(
          "api/src/test/scala/a/OneTest.scala",
          "api_it/src/test/scala/a/TwoTest.scala",
          "common_test/src/main/scala/a/Kit.scala")
    }
  }

  "the `test-tree` rows" should {
    "add a tree beside src/test/scala to every module's test sources" in {
      val root = Files.createTempDirectory("test-clones-trees")
      Seq("api/src/test/scala/a/One.scala", "api/src/it/scala/a/Two.scala", "api/src/page/scala/a/Three.scala").foreach { path =>
        val file = root.resolve(path)
        Files.createDirectories(file.getParent)
        Files.writeString(file, "object X\n")
      }
      TestClones.testSources(root, TestRules.Everything).map(_.path) shouldBe Seq("api/src/test/scala/a/One.scala")
      TestClones.testSources(root, TestRules.Everything.copy(testTrees = Seq("src/it/scala", "src/page/scala"))).map(_.path) shouldBe
        Seq("api/src/it/scala/a/Two.scala", "api/src/page/scala/a/Three.scala", "api/src/test/scala/a/One.scala")
    }
  }

  "the `test-method-lines` rule" should {
    def parsed(source: String) = Seq("a/LongTest.scala" -> MethodMeasures.parse("a/LongTest.scala", source))
    val body = (1 to 4).map(n => s"    val v$n = $n").mkString("\n")

    "list a test method past its limit, keyed with its lines, and none at it" in {
      val source = s"class LongTest {\n  def long(): Unit = {\n$body\n  }\n  def short(): Unit = ()\n}"
      val long = TestClones.longMethods(parsed(source), 5, TestRules.Everything)
      long shouldBe Seq("a/LongTest.scala:LongTest.long" -> 6)
      TestClones.longMethods(parsed(source), 6, TestRules.Everything) shouldBe empty
      TestClones.lengthRows(5, long) shouldBe Seq("limit\ttest-method-lines\t5", "test-method-lines\ta/LongTest.scala:LongTest.long\t6")
    }
  }

  "a clone between two test files" should {
    val two =
      groups("a/OneTest.scala" -> source("One", block("f", 10)), "a/TwoTest.scala" -> source("Two", block("g", 10)))

    "be a row for each file, with the lines of its copy, the limits and the vacuity floor" in {
      val lines = two.head.copies.map(c => c.endLine - c.startLine + 1)
      TestClones.rows(2, two) shouldBe Seq(
        "scanned\ttest-sources\t2",
        "limit\ttest-clone-lines\t0",
        "limit\ttest-clone-tokens\t50",
        s"test-clone-lines\ta/OneTest.scala\t${lines.head}",
        s"test-clone-lines\ta/TwoTest.scala\t${lines.last}"
      )
    }

    "be explained at each file, naming the copy and its twin" in {
      val explained = TestClones.explained(two)
      explained should have size 2
      explained.head should startWith("test-clone-lines\ta/OneTest.scala\tfinding\ta/OneTest.scala:")
      explained.head should include("also in a/TwoTest.scala:")
    }
  }

  "the row of a file" should {
    val three = Seq("a/One.scala", "a/Two.scala", "a/Three.scala").zipWithIndex.map((p, i) =>
      p -> source(s"O$i", block(s"f$i", 10)))

    "stay its own key when one copy of a group of three is fixed: no new key, only a fall" in {
      val before = TestClones.rows(3, groups(three*)).filter(_.startsWith("test-clone-lines")).map(_.split('\t')(1))
      val after =
        TestClones.rows(3, groups(three.take(2)*)).filter(_.startsWith("test-clone-lines")).map(_.split('\t')(1))
      before.toSet shouldBe Set("a/One.scala", "a/Two.scala", "a/Three.scala")
      after.toSet.subsetOf(before.toSet) shouldBe true
    }

    "not rise when an edit in the middle of a clone splits it in two groups" in {
      val long = block("f", 30)
      val edited = long.replace("val v15 = xs.map(x => x * 15 + 1)", "val v15 = xs.map(x => x * 16 + 2)")
      edited should not be long
      val whole =
        TestClones.linesByFile(groups("a/One.scala" -> source("One", long), "a/Two.scala" -> source("Two", long)))
      val split = groups("a/One.scala" -> source("One", long), "a/Two.scala" -> source("Two", edited))
      split.size should be > 1
      split.flatMap(_.copies).count(_.path == "a/One.scala") should be > 1 // counting copies would have risen
      TestClones.linesByFile(split).toMap.apply("a/One.scala").size should be <= whole.toMap.apply("a/One.scala").size
    }

    "count the lines of overlapping copies once, and copying a block raises it" in {
      val one = groups(
        "a/One.scala" -> source("One", block("f", 10) + block("g", 10)),
        "a/Two.scala" -> source("Two", block("h", 10)))
      val more = groups(
        "a/One.scala" -> source("One", block("f", 10) + block("g", 10)),
        "a/Two.scala" -> source("Two", block("h", 10)),
        "a/Three.scala" -> source("Three", block("k", 10)))
      val lines = TestClones.linesByFile(one).toMap
      lines("a/One.scala").size should be <= 2 * lines("a/Two.scala").size
      TestClones.linesByFile(more).toMap.apply("a/Two.scala").size shouldBe lines("a/Two.scala").size
      TestClones.linesByFile(more).map(_._1) should contain("a/Three.scala")
    }
  }

  // Readability first (lane T6, 2026-12-12): what a reader needs to see in each test is not counted.

  /** A spec of one test: its own setup (no run of 50 tokens shared with another seed's), then `rest`. */
  private def spec(name: String, seed: Int, rest: String): String =
    s"package a\n\nclass $name extends AnyWordSpec {\n  \"the service\" should {\n    \"answer\" in {\n" +
      (1 to 4)
        .map(i => s"      val v$i = Seq($seed, $i).map(x => x * ${seed * 10 + i} + 1).filter(_ > ${seed + i}).sum\n")
        .mkString +
      rest + "    }\n  }\n}\n"

  private def cloneLines(sources: (String, String)*): Map[String, Int] =
    TestClones.linesByFile(groups(sources*)).map((path, lines) => path -> lines.size).toMap

  private def twoSpecsSharing(shared: String): Map[String, Int] =
    cloneLines("a/OneTest.scala" -> spec("OneTest", 1, shared), "a/TwoTest.scala" -> spec("TwoTest", 2, shared))

  "assertions two tests repeat" should {
    val repeatedAssertions = Map(
      "ScalaTest matchers, a multi-line expected value among them" ->
        """      v1 shouldBe Seq(
          |        Row(1, "a", BigDecimal("1.5")),
          |        Row(2, "b", BigDecimal("2.5")),
          |        Row(3, "c", BigDecimal("3.5")))
          |      v2 should contain theSameElementsAs Seq(Row(1, "a", BigDecimal("1.5")), Row(2, "b", BigDecimal("2.5")))
          |      v3 should not be empty
          |      v4.toString should startWith("Row(1, a, 1.5)")
          |      s"$v4" shouldBe "the rows as stored, the first two of them, and the third of them as well"
          |""".stripMargin,
      "a multi-line interpolated expected value" ->
        """      v1.mkString shouldBe
          |        s'''[
          |          {"id": ${v1.size}, "name": ${v2.toString}, "amount": ${BigDecimal("1.5")}, "seed": ${v3 + v4}},
          |          {"id": ${v1.size}, "name": ${v2.toString}, "amount": ${BigDecimal("2.5")}, "seed": ${v3 + v4}},
          |          {"id": ${v1.size}, "name": ${v2.toString}, "amount": ${BigDecimal("3.5")}, "seed": ${v3 + v4}}
          |        ]'''
          |""".stripMargin.replace("'''", "\"\"\""),
      "must matchers" ->
        """      v1 mustBe Seq(Row(1, "a", BigDecimal("1.5")), Row(2, "b", BigDecimal("2.5")), Row(3, "c", BigDecimal("3.5")))
          |      v2 must contain theSameElementsAs Seq(Row(1, "a", BigDecimal("1.5")), Row(2, "b", BigDecimal("2.5")))
          |""".stripMargin,
      "assert and fail calls" ->
        """      assert(v1 == Seq(Row(1, "a", BigDecimal("1.5")), Row(2, "b", BigDecimal("2.5"))), "the rows as stored")
          |      v2.headOption.getOrElse(fail(s"no row among ${Seq(Row(1, "a", BigDecimal("1.5")), Row(2, "b"))}"))
          |      assert(v3 > 0 && v4 > 0 && v1 != v2, "every value positive and the two lists apart")
          |""".stripMargin,
      "a scalamock verification" ->
        """      (repository.save _)
          |        .verify(
          |          Seq(Row(1, "a", BigDecimal("1.5")), Row(2, "b", BigDecimal("2.5")), Row(3, "c", BigDecimal("3.5"))),
          |          Seq(Row(4, "d", BigDecimal("4.5")), Row(5, "e", BigDecimal("5.5"))))
          |        .once()
          |""".stripMargin,
      "a scalamock expectation that the call never comes" ->
        """      (repository.delete _)
          |        .expects(Row(1, "a", BigDecimal("1.5")), Row(2, "b", BigDecimal("2.5")), Row(3, "c", BigDecimal("3.5")), 4)
          |        .returning(Seq(Row(4, "d", BigDecimal("4.5")), Row(5, "e", BigDecimal("5.5"))))
          |        .never()
          |""".stripMargin,
      "a matcher of an exception, either side of the action" ->
        """      an[IllegalStateException] should be thrownBy service.run(v1)
          |      the[IllegalStateException] thrownBy service.run(v4) should have message "the rows as stored are not the rows"
          |      the[IllegalArgumentException] thrownBy service.run(v3) should have message "the rows as asked are not stored"
          |""".stripMargin,
      "intercept and assertThrows" ->
        """      intercept[IllegalStateException](service.run(v2))
          |      assertThrows[IllegalArgumentException](service.run(v3))
          |      intercept[UnsupportedOperationException](service.run(v4))
          |      assertThrows[IndexOutOfBoundsException](service.run(v1))
          |      intercept[java.util.NoSuchElementException](service.run(v2))
          |""".stripMargin,
      "an exception kept for its message" ->
        """      val refusal = the[IllegalArgumentException] thrownBy service.run(v1)
          |      val refused = an[IllegalStateException] thrownBy service.run(v2)
          |      val missing = a[java.util.NoSuchElementException] thrownBy service.run(v3)
          |      val unsupported = the[UnsupportedOperationException] thrownBy service.run(v4)
          |""".stripMargin,
      "a matcher inside a call's arguments" ->
        """      withClue("the rows as stored")(v1 shouldBe Seq(Row(1, "a", BigDecimal("1.5")), Row(2, "b", BigDecimal("2.5"))))
          |      v2.foreach(row => row should be(Row(1, "a", BigDecimal("1.5"))))
          |""".stripMargin
    )

    repeatedAssertions.foreach { (form, assertions) =>
      s"not be a clone: $form" in {
        twoSpecsSharing(assertions) shouldBe Map.empty
      }
    }

    "be a clone once a 50-token run would remain without them (the fixture is able to find one)" in {
      val asCode = repeatedAssertions("ScalaTest matchers, a multi-line expected value among them")
        .replace(" shouldBe ", " == ")
        .replace(" should contain theSameElementsAs ", " ++ ")
        .replace(" should not be empty", ".isEmpty")
        .replace(" should startWith(", ".startsWith(")
      twoSpecsSharing(asCode).keySet shouldBe Set("a/OneTest.scala", "a/TwoTest.scala")
    }
  }

  "setup two tests repeat" should {
    val repeatedSetup =
      """      val shouldRetry = service.shouldSend(Row(1, "a", BigDecimal("1.5")), Row(2, "b", BigDecimal("2.5")))
        |      val rows = Seq(Row(1, "the rows should be stored", BigDecimal("1.5")), Row(2, "b", BigDecimal("2.5")))
        |      // the rows should be kept in order
        |      val saved = rows.map(row => repository.save(row, shouldRetry)).filter(_.isRight).size
        |""".stripMargin

    "still be a clone, though it holds the word should" in {
      twoSpecsSharing(repeatedSetup).keySet shouldBe Set("a/OneTest.scala", "a/TwoTest.scala")
    }

    "still be a clone with each test's own assertions between it, the assertion lines not counted" in {
      def withAssertion(seed: Int) = repeatedSetup + s"      saved shouldBe $seed\n" + repeatedSetup
      val sources = Seq(1, 2).map(seed => s"a/Test$seed.scala" -> spec(s"Test$seed", seed, withAssertion(seed)))
      val assertionLine = sources.head._2.linesIterator.indexWhere(_.contains("saved shouldBe")) + 1
      val lines = TestClones.linesByFile(groups(sources*)).toMap
      lines.keySet shouldBe Set("a/Test1.scala", "a/Test2.scala")
      lines("a/Test1.scala") should contain(assertionLine - 1)
      lines("a/Test1.scala") should contain(assertionLine + 1)
      lines("a/Test1.scala") should not contain assertionLine
    }

    "not join the setup either side of each test's own assertion into one run neither side is alone" in {
      val before = "      val rows = Seq(Row(1, \"a\"), Row(2, \"b\")).filter(_.id > 0)\n"
      val after = "      val total = rows.map(row => row.id * 2).sum + rows.size\n"
      def around(between: String) = cloneLines(
        "a/OneTest.scala" -> spec("OneTest", 1, before + between.replace("$seed", "1") + after),
        "a/TwoTest.scala" -> spec("TwoTest", 2, before + between.replace("$seed", "2") + after)
      )
      around("") should not be empty // together they are one run
      around("      rows.size shouldBe $seed\n") shouldBe Map.empty
    }

    "still count the action of an exception check" in {
      val action =
        """      intercept[IllegalStateException] {
          |        val rows = Seq(Row(1, "a", BigDecimal("1.5")), Row(2, "b", BigDecimal("2.5")), Row(3, "c", BigDecimal("3.5")))
          |        service.run(rows.map(row => row.copy(amount = row.amount * 2)), Row(4, "d", BigDecimal("4.5")))
          |      }
          |""".stripMargin
      twoSpecsSharing(action).keySet shouldBe Set("a/OneTest.scala", "a/TwoTest.scala")
      val thrownBy =
        """      the[IllegalStateException] thrownBy service.run(
          |        Seq(Row(1, "a", BigDecimal("1.5")), Row(2, "b", BigDecimal("2.5")), Row(3, "c", BigDecimal("3.5"))),
          |        Row(4, "d", BigDecimal("4.5"))) should have message "refused"
          |""".stripMargin
      twoSpecsSharing(thrownBy).keySet shouldBe Set("a/OneTest.scala", "a/TwoTest.scala")
    }
  }

  "a call's argument names" should {
    val named =
      """      val row = Row(id = 1, name = "a", amount = BigDecimal("1.5"), currency = "EUR", note = "the first", kept = true)
        |      val next = row.copy(id = 2, name = "b", amount = BigDecimal("2.5"), currency = "USD", note = "the next")
        |      val last = row.copy(id = 3, name = "c", amount = BigDecimal("3.5"), currency = "GBP", note = "the last")
        |""".stripMargin
    val unnamed =
      """      val row = Row(1, "a", BigDecimal("1.5"), "EUR", "the first", true)
        |      val next = row.copy(2, "b", BigDecimal("2.5"), "USD", "the next")
        |      val last = row.copy(3, "c", BigDecimal("3.5"), "GBP", "the last")
        |""".stripMargin

    "add nothing: a named call against the same call without names counts as two unnamed ones" in {
      val withNames =
        cloneLines("a/OneTest.scala" -> spec("OneTest", 1, named), "a/TwoTest.scala" -> spec("TwoTest", 2, unnamed))
      withNames shouldBe twoSpecsSharing(unnamed)
      withNames.keySet shouldBe Set("a/OneTest.scala", "a/TwoTest.scala")
    }

    "leave every definition and comparison as it was" in {
      val code =
        """val total = 3
          |var count = 4
          |case class Row(id: Int = 1, name: String = "a")
          |def make(id: Int = 2) = Row(id, name = "b")
          |check(total == count, count >= 3, (x: Int) => x)
          |""".stripMargin
      TestCloneText.counted(code) shouldBe code.replace("name = \"b\"", "       \"b\"")
    }
  }

  "the text counted" should {
    "keep every line, so each copy's lines stay the source's" in {
      val text = spec("OneTest", 1, repeatedLine)
      TestCloneText.counted(text).split("\n", -1).length shouldBe text.split("\n", -1).length
    }

    "leave the spec's structure: a should block, an it should clause, the matchers mixed in" in {
      val structure =
        """class ServiceTest extends AnyFlatSpec with should.Matchers { run() }
          |"the service" should {
          |  "answer" in { run() }
          |}
          |it should "answer" in { run() }
          |they should "answer" in { run() }
          |""".stripMargin
      TestCloneText.counted(structure) shouldBe structure
    }

    "take out a matcher after a string that is no spec's structure" in {
      TestCloneText.counted("s\"$id\" shouldBe text\n").trim should startWith("expectation")
      TestCloneText.counted("s\"$id\" shouldBe text\n") should not include "text"
    }

    "take the call count off a scalamock expectation and leave the stub it sets up" in {
      val expectations =
        """(repository.save _).expects(row).returning(Right(())).once()
          |(repository.find _).expects(id).returning(Some(row)).repeated(3).times()
          |(repository.list _).expects().returning(Nil).twice()
          |""".stripMargin
      val counted = TestCloneText.counted(expectations)
      counted should include("(repository.save _).expects(row).returning(Right(()))")
      counted should include("(repository.find _).expects(id).returning(Some(row))")
      counted should include("(repository.list _).expects().returning(Nil)")
      Seq("once", "repeated", "times", "twice").foreach(count => counted should not include count)
    }

    "leave a matcher word inside a string, a comment or an interpolation's string" in {
      val text =
        """val message = s"the value ${Seq("a shouldBe b").mkString} should be kept" // x shouldBe y
          |/* v shouldBe w */ run(message)
          |""".stripMargin
      TestCloneText.counted(text) shouldBe text
    }
  }

  private val repeatedLine = "      v1 shouldBe Seq(1, 2, 3)\n"
}
