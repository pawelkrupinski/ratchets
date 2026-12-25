package ratchets.quality

import org.scalatest.matchers.should.Matchers
import org.scalatest.wordspec.AnyWordSpec

class WarningSuppressionsTest extends AnyWordSpec with Matchers {

  private def flagged(body: String): Seq[String] =
    WarningSuppressions.of(Seq("Example.scala" -> s"object Example {\n$body\n}")).map(_.written)

  "suppress-warnings" should {
    "count both annotations on a class, a def, a val and an expression" in {
      flagged("@SuppressWarnings(Array(\"all\")) class A") should have size 1
      flagged("@nowarn class A") should have size 1
      flagged("@SuppressWarnings(Array(\"unchecked\")) def f = 1") should have size 1
      flagged("@nowarn(\"msg=unused\") def f = 1") should have size 1
      flagged("@SuppressWarnings(Array(\"all\")) val a = 1") should have size 1
      flagged("@nowarn val a = 1") should have size 1
      flagged("val a = (xs.head: @nowarn)") should have size 1
      flagged("val a = (xs.head: @SuppressWarnings(Array(\"all\")))") should have size 1
      flagged("@scala.annotation.nowarn def f = 1") should have size 1
      flagged("@java.lang.SuppressWarnings(Array(\"all\")) def f = 1") should have size 1
      flagged("@nowarn def f = 1; @SuppressWarnings(Array(\"all\")) def g = 2") should have size 2
    }

    "leave a string, a comment, an import and another annotation alone" in {
      flagged("val a = \"@SuppressWarnings and @nowarn\"") shouldBe empty
      flagged("// @nowarn\n/* @SuppressWarnings(Array(\"all\")) */\nval a = 1") shouldBe empty
      flagged("/** @nowarn */\ndef f = 1") shouldBe empty
      WarningSuppressions.of(Seq("A.scala" -> "import scala.annotation.nowarn\nobject A")) shouldBe empty
      flagged("@deprecated def f = 1; @unused val a = 1; val nowarn = 1; def SuppressWarnings = 2") shouldBe empty
    }

    "say where each one is, with the remedy, and write the rows" in {
      val hits = WarningSuppressions.of(Seq("B.scala" -> "object B {\n  @nowarn def f = 1\n  @SuppressWarnings(Array(\"all\")) def g = 2\n}", "A.scala" -> "object A"))
      hits.map(h => (h.path, h.line)) shouldBe Seq("B.scala" -> 2, "B.scala" -> 3)
      WarningSuppressions.rows(2, hits) shouldBe Seq(
        "scanned\tsuppress-warnings-sources\t2",
        "limit\tsuppress-warnings\t0",
        "suppress-warnings\tB.scala\t2"
      )
      WarningSuppressions.explained(hits).head should (include("B.scala:2") and include("scala-warnings-exceptions table") and include("suppress-warnings-exceptions table"))
    }
  }
}
