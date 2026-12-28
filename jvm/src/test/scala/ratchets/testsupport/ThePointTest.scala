package ratchets.testsupport

import org.scalatest.matchers.should.Matchers
import org.scalatest.wordspec.AnyWordSpec
import ratchets.testsupport.ThePoint.thePoint

class ThePointTest extends AnyWordSpec with Matchers {

  "thePoint" should {
    "run its block once, where it stands" in {
      val runs = new java.util.concurrent.atomic.AtomicInteger()
      thePoint { runs.incrementAndGet() shouldBe 1 }
    }
  }
}
