package ratchets.quality

import ratchets.TestRules
import java.nio.charset.StandardCharsets
import java.nio.file.{Files, Path}

import org.scalatest.matchers.should.Matchers
import org.scalatest.wordspec.AnyWordSpec

/** The rows the ratchets read: only production `src/main/scala` is measured, and a method past a limit is a row (a new
  * one, which bin/quality_ratchet.py fails without a baseline row), a method within every limit none.
  */
class QualityReportTest extends AnyWordSpec with Matchers {

  private def withRoot(files: (String, String)*)(test: Path => Unit): Unit = {
    val root = Files.createTempDirectory("quality-report")
    files.foreach { (path, text) =>
      val file = root.resolve(path)
      Files.createDirectories(file.getParent)
      Files.write(file, text.getBytes(StandardCharsets.UTF_8))
    }
    test(root)
  }

  /** A method nesting `depth` ifs, each with an else: cognitive 1 + 2 + ... + depth + depth, cyclomatic depth + 1. */
  private def nestedIfs(name: String, depth: Int): String =
    s"  def $name(x: Int): Int = {\n" + (1 to depth).map(i => s"${"  " * i}if (x > $i) {\n").mkString +
      s"${"  " * (depth + 1)}x\n" + (depth to 1 by -1).map(i => s"${"  " * i}} else 0\n").mkString + "  }\n"

  "the rows" should {
    "hold the counts, the limits and each production method past one, when test and excluded sources are not read" in {
      val hairy =
        s"package a\nobject Hairy {\n${nestedIfs("deep", 5)}${nestedIfs("middling", 3)}  def flat(x: Int): Int = x\n}\n"
      withRoot(
        "api/src/main/scala/a/Hairy.scala" -> hairy,
        "api/src/test/scala/a/HairyTest.scala" -> s"package a\nobject HairyTest {\n${nestedIfs("deep", 5)}}\n",
        "common_test/src/main/scala/a/Kit.scala" -> s"package a\nobject Kit {\n${nestedIfs("deep", 5)}}\n",
        "quality/src/main/scala/a/Tool.scala" -> s"package a\nobject Tool {\n${nestedIfs("deep", 5)}}\n"
      ) { root =>
        val sources = QualityReport.productionSources(root, TestRules.Everything)
        sources.map(_.path) shouldBe Seq("api/src/main/scala/a/Hairy.scala")
        QualityReport.rows(sources, QualityReport.measure(sources)) shouldBe Seq(
          "scanned\tsources\t1",
          "scanned\tmethods\t3",
          "limit\tcognitive\t10",
          "limit\tcyclomatic\t10",
          "limit\tinner-defs\t2",
          "limit\tmethod-lines\t50",
          "limit\tfile-lines\t500",
          // five nested ifs: 1+2+3+4+5 for the ifs, one per else: 20; three: 6 + 3 = 9, within 10
          "cognitive\tapi/src/main/scala/a/Hairy.scala:Hairy.deep\t20"
        )
      }
    }
  }

  "a declared data table" should {
    "count in no method row and none of its source's lines; one that is no data, a row naming it" in {
      val table = "  val table: Seq[String] = Seq(\n" + "    \"row\",\n" * 60 + "  )\n"
      val source = s"package a\nobject Rows {\n$table  val logic: Seq[String] = Seq(\n" + "    \"row\",\n" * 59 +
        "  ).map(_.trim)\n" + "  // pad\n" * 377 + "}\n"
      withRoot(
        "api/src/main/scala/a/Rows.scala" -> source,
        DataTables.DeclaredPath -> ("# declared\ntable\tapi/src/main/scala/a/Rows.scala:Rows.table\t2026-11-22\twhy\n" +
          "table\tapi/src/main/scala/a/Rows.scala:Rows.logic\t2026-11-22\twhy\n" +
          "table\tapi/src/main/scala/a/Gone.scala:Gone.t\t2026-11-22\twhy\n")
      ) { root =>
        val sources = QualityReport.productionSources(root, TestRules.Everything)
        sources.map(_.lineCount) shouldBe Seq(503)
        val tables = QualityReport.dataTables(sources, DataTables.declared(root))
        QualityReport.rows(sources, QualityReport.measure(sources), tables).filterNot(_.matches("(limit|scanned)\t.*")) shouldBe
          Seq(
            "method-lines\tapi/src/main/scala/a/Rows.scala:Rows.logic\t61",
            "not-data-table\tapi/src/main/scala/a/Gone.scala:Gone.t\t0",
            "not-data-table\tapi/src/main/scala/a/Rows.scala:Rows.logic\t125",
            "data-table\tapi/src/main/scala/a/Rows.scala:Rows.table\t62"
          )
        // without the table file: no data table, the source's every line counted
        QualityReport.dataTables(sources, DataTables.declared(root.resolve("nowhere"))) shouldBe empty
      }
    }
  }

  "a method past 50 lines and a source past 500" should {
    "each be a length row, when a method of 50 lines and a source of 500 are none" in {
      def longMethod(name: String, lines: Int) =
        s"  def $name: Int = {\n" + "    println(1)\n" * (lines - 3) + "    1\n  }\n"
      val long =
        s"package a\nobject Long {\n${longMethod("long", 51)}${longMethod("fits", 50)}" + "  // pad\n" * 397 + "}\n"
      val fits = s"package a\nobject Fits {\n" + "  // pad\n" * 497 + "}\n"
      withRoot("api/src/main/scala/a/Long.scala" -> long, "api/src/main/scala/a/Fits.scala" -> fits) { root =>
        val sources = QualityReport.productionSources(root, TestRules.Everything)
        sources.map(_.lineCount) shouldBe Seq(500, 501)
        QualityReport.rows(sources, QualityReport.measure(sources)).filterNot(_.matches("(limit|scanned)\t.*")) shouldBe
          Seq(
            "method-lines\tapi/src/main/scala/a/Long.scala:Long.long\t51",
            "file-lines\tapi/src/main/scala/a/Long.scala\t501")
      }
    }
  }

  "the per-source file" should {
    "hold every production source with its lines and its methods' summed cognitive complexity, a method-less one 0" in {
      val hairy = s"package a\nobject Hairy {\n${nestedIfs("deep", 5)}${nestedIfs("middling", 4)}}\n"
      withRoot(
        "api/src/main/scala/a/Hairy.scala" -> hairy,
        "api/src/main/scala/a/Plain.scala" -> "package a\nfinal case class Plain(x: Int)\n"
      ) { root =>
        val sources = QualityReport.productionSources(root, TestRules.Everything)
        // deep 20 + middling 14 (the rows spec above)
        QualityReport.files(sources, QualityReport.measure(sources)) shouldBe Seq(
          s"api/src/main/scala/a/Hairy.scala\t${hairy.linesIterator.size}\t34",
          "api/src/main/scala/a/Plain.scala\t2\t0"
        )
      }
    }
  }

  "a method of a name already seen in its owner" should {
    "be keyed by its ordinal, never by its line" in {
      val methods = MethodMeasures.of("A.scala", "object A { def f(x: Int) = x; def f(x: String) = x }")
      methods.map(QualityReport.keyed("A.scala", _).map(_.key)) shouldBe Right(Seq("A.scala:A.f", "A.scala:A.f#2"))
    }
  }

  "a source scalameta cannot parse" should {
    "fail the measure, naming it" in {
      val error =
        intercept[IllegalStateException](
          QualityReport.measure(Seq(QualityReport.SourceFile("Broken.scala", "object {"))))
      error.getMessage should include("Broken.scala:1")
    }
  }

  "the data types of the collaborators parameters rule" should {
    val why = "a stated reason of more than twenty characters"
    val table = {
      val file = java.nio.file.Files.createTempFile("collaborators", ".tsv")
      java.nio.file.Files.writeString(file, "# header\na.Country\tdata\nb.Country\tdata\na.Clock\tcollaborator\nb.Clock\tdata\n")
      file
    }

    "be the simple names recorded as data and never as a collaborator" in {
      val rules = ratchets.config.MeasureRules.parse(Seq(s"parameters-rule\tcollaborators\t$why"))
      QualityReport.parameterDataTypes(rules, Some(table)) shouldBe Some(Set("Country"))
    }

    "be none under the default rule, and refuse a table without the rule or the rule without a table" in {
      val rules = ratchets.config.MeasureRules.parse(Seq(s"parameters-rule\tcollaborators\t$why"))
      QualityReport.parameterDataTypes(ratchets.config.MeasureRules.Empty, None) shouldBe None
      an[IllegalArgumentException] should be thrownBy QualityReport.parameterDataTypes(ratchets.config.MeasureRules.Empty, Some(table))
      an[IllegalArgumentException] should be thrownBy QualityReport.parameterDataTypes(rules, None)
    }
  }

  "the command line" should {
    val usage = "usage: --a <x> --b <y>"

    "be read as key-value pairs" in {
      QualityReport.options(Array("--a", "1", "--b", "2", "--c", "3"), Seq("--a", "--b"), usage) shouldBe
        Map("--a" -> "1", "--b" -> "2", "--c" -> "3")
    }

    "be refused with the usage for an odd count or a missing required key" in {
      the[IllegalArgumentException] thrownBy QualityReport.options(Array("--a", "1", "--b"), Seq("--a"), usage) should have message usage
      the[IllegalArgumentException] thrownBy QualityReport.options(Array("--a", "1"), Seq("--a", "--b"), usage) should have message usage
    }
  }

  "a measure's result" should {
    "be its value when every source was read" in {
      QualityReport.readOrFail("families", Right(Seq(1, 2))) shouldBe Seq(1, 2)
    }

    "fail the run, naming the measure and each source it could not read" in {
      the[IllegalStateException] thrownBy QualityReport.readOrFail("families", Left(Seq("A.scala:1 boom", "B.scala:2 bang"))) should
        have message "quality: families cannot read 2 source(s):\nA.scala:1 boom\nB.scala:2 bang"
    }
  }

  "a measurement made without hand-written JSON findings" should {
    "hold none" in {
      QualityReport.Measurement(Map.empty, Map.empty, Map.empty, Map.empty, Map.empty, Map.empty).handJson shouldBe empty
    }
  }

  "the clone report" should {
    "list each group's tokens, lines and copies after its heading" in {
      val group = Clones.Group(60, 8, Seq(Clones.Copy("a/One.scala", 3, 10, 1, 2), Clones.Copy("a/Two.scala", 5, 12, 1, 2)))
      QualityReport.cloneReport(Seq(group)) shouldBe Seq(
        "",
        "## Duplication",
        "",
        s"1 clone groups of ${Clones.MinimumTokens} tokens or more (PMD CPD).",
        "",
        "| tokens | lines | copies |",
        "|---|---|---|",
        "| 60 | 8 | `a/One.scala:3-10` `a/Two.scala:5-12` |"
      )
    }
  }
}
