package ratchets.quality

import org.scalatest.matchers.should.Matchers
import org.scalatest.wordspec.AnyWordSpec

/** Where `thePoint { }` may stand (lane qm1, Paweł 2026-12-15): one marker per test case, as its last statement. */
class PointMarkersTest extends AnyWordSpec with Matchers {

  private val path = "m/src/test/scala/tools/RefundTest.scala"

  /** The findings of a spec whose body is `tests`. */
  private def findings(tests: String): Seq[(Int, PointMarkers.Rule)] =
    PointMarkers
      .of(Seq(path -> s"package tools\n\nclass RefundTest extends AnyWordSpec with Matchers {\n$tests}\n"))
      .toOption
      .get
      .map(f => f.line -> f.rule)

  "one marker closing its test case" should {
    "pass, in each way a test case is registered" in {
      findings("""  "a declined deposit" should {
          |    "be refunded" in {
          |      val refunds = decline()
          |      thePoint {
          |        refunds.size shouldBe 1
          |      }
          |    }
          |  }
          |  it should "refund once" in { thePoint { refunded shouldBe 1 } }
          |  test("a refund") {
          |    val sent = refund()
          |    thePoint(sent shouldBe true)
          |  }
          |""".stripMargin) shouldBe empty
    }
    "pass as the last statement of the wrapper the test ends in" in {
      findings("""  "a refund" in {
          |    val id = refund()
          |    eventually {
          |      val row = read(id)
          |      thePoint { row.status shouldBe "Sent" }
          |    }
          |  }
          |  "a refund report" in withReport { report =>
          |    thePoint { report.lines should have size 2 }
          |  }
          |  "a refund future" in {
          |    for { sent <- refund() } yield thePoint { sent shouldBe true }
          |  }
          |  "a refund observer" in {
          |    new Observer {
          |      thePoint { observed shouldBe 1 }
          |    }
          |  }
          |""".stripMargin) shouldBe empty
    }
  }

  "a second marker in one test case" should {
    "be refused at the second one, a nested marker included" in {
      findings("""  "a refund" in {
          |    thePoint { first shouldBe 1 }
          |    thePoint { second shouldBe 2 }
          |  }
          |  "a nested refund" in {
          |    thePoint {
          |      thePoint { inner shouldBe 1 }
          |    }
          |  }
          |""".stripMargin) shouldBe Seq(
        5 -> PointMarkers.Rule.LastStatement,
        6 -> PointMarkers.Rule.OnePerTest,
        10 -> PointMarkers.Rule.OnePerTest)
    }
  }

  "a marker inside a call that registers no test case" should {
    "be refused, as it belongs to no test body" in {
      findings("""  registry.test("a refund") {
          |    thePoint { refunds.size shouldBe 1 }
          |  }
          |""".stripMargin) shouldBe Seq(5 -> PointMarkers.Rule.LastStatement)
    }
  }

  "a marker that is not the test case's last statement" should {
    "be refused" in {
      findings("""  "a refund" in {
          |    thePoint { refunds.size shouldBe 1 }
          |    emails.size shouldBe 1
          |  }
          |""".stripMargin) shouldBe Seq(5 -> PointMarkers.Rule.LastStatement)
    }
  }

  "a marker outside every test case" should {
    "be refused: a helper's assertions mark no test's point" in {
      findings("""  private def sentRefundEmail(to: String) = thePoint { email.to shouldBe to }
          |""".stripMargin) shouldBe Seq(4 -> PointMarkers.Rule.LastStatement)
    }
  }

  "the refusal" should {
    "name the source, the line and the rule broken" in {
      val found = PointMarkers
        .of(Seq(path -> "class T {\n  \"a\" in {\n    thePoint { a shouldBe 1 }\n    b shouldBe 2\n  }\n}\n"))
        .toOption
        .get
      PointMarkers.rows(found) shouldBe Seq("limit\tpoint-marker\t0", s"point-marker\t$path\t1")
      PointMarkers.explained(found) shouldBe Seq(
        s"point-marker\t$path\tfinding\t$path:3\t${PointMarkers.Rule.LastStatement.says}")
    }
  }

  "a source not naming the marker" should {
    "not be parsed: it cannot break a rule" in {
      PointMarkers.of(Seq("m/src/test/scala/Broken.scala" -> "class { (")) shouldBe Right(Nil)
    }
  }

  "a source naming the marker that cannot be parsed" should {
    "be said, never read as breaking nothing" in {
      PointMarkers.of(Seq("m/src/test/scala/Broken.scala" -> "class { thePoint (")).isLeft shouldBe true
    }
  }
}
