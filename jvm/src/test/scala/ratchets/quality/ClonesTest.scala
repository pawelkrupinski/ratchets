package ratchets.quality

import ratchets.quality.CloneSources.{block, source}
import net.sourceforge.pmd.lang.document.FileId
import net.sourceforge.pmd.reporting.Report
import org.scalatest.LoneElement
import org.scalatest.matchers.should.Matchers
import org.scalatest.wordspec.AnyWordSpec

/** CPD over sources held in memory: a block of 50+ tokens copied is a clone group, a shorter one is not, imports alike
  * are none, and the rows key a group by the files it spans.
  */
class ClonesTest extends AnyWordSpec with Matchers with LoneElement {

  "a block of 50 tokens or more in two files" should {
    "be one clone group with a copy in each" in {
      val groups =
        Clones.of(Seq("a/One.scala" -> source("One", block("f", 10)), "a/Two.scala" -> source("Two", block("g", 10))))
      groups.loneElement.tokens should be >= Clones.MinimumTokens
      groups.loneElement.files shouldBe Seq("a/One.scala", "a/Two.scala")
      QualityReport.cloneRows(groups) shouldBe
        Seq("limit\tcopies\t0", "limit\tclone-tokens\t50", "copies\ta/One.scala|a/Two.scala\t2")
    }
  }

  "a block under 50 tokens" should {
    "be no clone" in {
      val groups =
        Clones.of(Seq("a/One.scala" -> source("One", block("f", 1)), "a/Two.scala" -> source("Two", block("g", 1))))
      groups shouldBe Nil
      // the same block IS a clone at a lower threshold, so the empty answer above is the threshold's
      Clones.of(
        Seq("a/One.scala" -> source("One", block("f", 1)), "a/Two.scala" -> source("Two", block("g", 1))),
        minimumTokens = 20) should not be empty
    }
  }

  "two sources importing alike" should {
    "be no clone, and keep their lines" in {
      val imports = (1 to 30).map(i => s"import a.b$i.{C$i, D$i}\n").mkString +
        "import scala.concurrent.{\n  ExecutionContext,\n  Future\n}\n"
      def importing(obj: String) = s"package a.b.c\n\n$imports\nobject $obj {\n  val x = 1\n}\n"
      Clones.of(Seq("a/One.scala" -> importing("One"), "a/Two.scala" -> importing("Two"))) shouldBe Nil
      val blanked = Clones.withoutImports(importing("One"))
      blanked.linesIterator.size shouldBe importing("One").linesIterator.size
      blanked should not include "import"
      blanked should not include "Future"
      blanked should include("object One {")
    }
  }

  "a third copy" should {
    "be counted in its group's row, when a copy within one file is keyed by that file alone" in {
      val three = Clones.of(
        Seq(
          "a/One.scala" -> source("One", block("f", 10)),
          "a/Two.scala" -> source("Two", block("g", 10)),
          "a/Three.scala" -> source("Three", block("h", 10))))
      Clones.rows(three) shouldBe Seq("a/One.scala|a/Three.scala|a/Two.scala" -> 3)
      val withinOne =
        Clones.of(Seq("a/One.scala" -> source("One", block("f", 10) + "  val sep = 1\n" + block("g", 10))))
      Clones.rows(withinOne) shouldBe Seq("a/One.scala" -> 2)
    }
  }

  "a run CPD abandons without calling the consumer (a source it cannot lex)" should {
    "fail naming its sources, never read as no clones" in {
      val abandoned: Clones.Perform = (_, _) => ()
      val failure = the[IllegalStateException] thrownBy
        Clones.of(Seq("a/Two.scala" -> "x", "a/One.scala" -> "y"), Clones.MinimumTokens, abandoned)
      failure.getMessage shouldBe "cpd: abandoned the run without a report over 2 source(s): a/One.scala, a/Two.scala"
    }
  }

  "a report carrying processing errors" should {
    "fail naming each unreadable source" in {
      val errors = Seq("a/Bad.scala", "a/Worse.scala").map(path =>
        new Report.ProcessingError(new IllegalArgumentException("unterminated"), FileId.fromPathLikeString(path)))
      val failure = the[IllegalStateException] thrownBy Clones.refuseErrors(errors)
      failure.getMessage should (startWith("cpd: cannot read 2 source(s):") and include("a/Bad.scala") and
        include("a/Worse.scala"))
      Clones.refuseErrors(Nil) shouldBe ()
    }
  }
}
