package ratchets.quality

import org.scalatest.matchers.should.Matchers
import org.scalatest.wordspec.AnyWordSpec

class SourceHitsTest extends AnyWordSpec with Matchers {

  "a source scalameta cannot parse" should {
    "fail the measure, naming the measure and the source" in {
      val failure = intercept[IllegalStateException](
        SourceHits.in("probe-measure", Seq("a/Broken.scala" -> "object Broken {")) { (_, _) => Nil })
      failure.getMessage should startWith("probe-measure: cannot parse a/Broken.scala: ")
    }
  }
}
