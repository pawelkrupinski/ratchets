package ratchets.quality

import org.scalatest.matchers.should.Matchers
import org.scalatest.wordspec.AnyWordSpec

/** The safety rows of a measured source: each kind's instances, counted by key, and their explanation lines. */
class SafetyRowsTest extends AnyWordSpec with Matchers {

  private val path = "m/src/main/scala/A.scala"
  private val measurement = QualityReport.measureAll(
    Seq(
      QualityReport.SourceFile(
        path,
        "object A {\n  def first(xs: List[Int]): Int = xs.head\n  def flag(on: Boolean): Int = if (on) 1 else 0\n}")))

  "the rows" should {
    "hold each kind's limit, then a row per key with an instance" in {
      SafetyRows.rows(measurement) should contain allOf (
        "limit\tpartial-call\t0",
        "limit\tboolean-parameter\t0",
        s"partial-call\t$path\t1",
        s"boolean-parameter\t$path:A.flag\t1"
      )
    }
  }

  "the explanation" should {
    "give one line an instance, naming its source, line and why" in {
      SafetyRows.explained(measurement) should contain allOf (
        s"partial-call\t$path\tfinding\t$path:2\t.head",
        s"boolean-parameter\t$path:A.flag\tfinding\t$path:3\ton: Boolean"
      )
    }
  }
}
