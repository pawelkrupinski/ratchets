package ratchets.bytecode

import org.scalatest.matchers.should.Matchers
import org.scalatest.wordspec.AnyWordSpec
import ratchets.TestRules

/** The `clock-reads` chains of a class-file fixture (ratchets.bytecode.sharedfixture) whose entry points share the callee
  * making both reads: one chain, charged once (2026-12-25: a consumer's `open`, `watch` and reopen driver of one stream
  * were three rows counting one pair).
  */
class SharedChainSpec extends AnyWordSpec with Matchers {

  private lazy val rows: Map[String, Int] = {
    val path = "jvm/src/test/scala/ratchets/bytecode/sharedfixture/Calls.scala"
    val sites = FixtureChains.sitesOf(
      Seq(MixedEffects.Source(path, CouplingFixtures.compiled("ratchets.bytecode.sharedfixture"))),
      MixedEffects.Rules(adapters = Nil, roots = Seq("**/Main.scala"), knowledge = TestRules.knowledge))
    sites.count(_.reaches.endsWith("java.time.Clock#instant()")) should be >= 5
    FixtureChains.clockRows(path, sites).toMap
  }

  "a chain several entry points reach" should {
    "be one row, at the topmost callee they share whose run makes every read" in {
      rows.get("Stream.ensureWatching") shouldBe Some(2)
    }

    "charge no entry point adding no read of its own" in {
      rows.get("Stream.watch") shouldBe None
      rows.get("Stream.open") shouldBe None
      rows.get("Stream.changeReopen") shouldBe None
    }

    "keep the row of an entry point reading the clock itself: a heavier chain" in {
      rows.get("Stream.stampedWatch") shouldBe Some(3)
    }
  }

  "a chain one entry point reaches" should {
    "stay at that entry point" in {
      rows.get("Ticker.tick") shouldBe Some(2)
    }
  }
}
