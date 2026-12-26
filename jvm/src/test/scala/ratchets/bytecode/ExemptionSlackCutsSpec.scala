package ratchets.bytecode

import ratchets.bytecode.Coupling.{Graph, Type}
import org.scalatest.matchers.should.Matchers
import org.scalatest.wordspec.AnyWordSpec

/** The sums a slack's cuts carry, which of them it suggests or withholds, and the held target a class file's binary
  * name counts as (ExemptionSlack.Cut, .Slack and .target), over hand-built values.
  */
class ExemptionSlackCutsSpec extends AnyWordSpec with Matchers {

  private given CanEqual[ExemptionSlack.Cut, ExemptionSlack.Cut] = CanEqual.derived

  private def slack(cuts: Seq[ExemptionSlack.Cut], fold: Option[ExemptionSlack.Cut] = None, fanOut: Int = 10) =
    ExemptionSlack.Slack("a.Asker", ExemptionSlack.Frozen, fanOut, Nil, Nil, Nil, Nil, cuts, fold)

  private val falling = ExemptionSlack.Cut("drop two", Set("a.X", "a.Y"), Seq("a.Holder" -> 1))
  private val rising = ExemptionSlack.Cut("drop one", Set("a.Z"), Seq("a.Holder" -> 2, "builds it itself" -> 0))
  private val folded = ExemptionSlack.Cut("fold the class away", Set("a.X", "a.Y", "a.Z"), Seq("a.Holder" -> -1))

  "a cut" should {
    "sum what it adds elsewhere less the targets it removes, and fall when that is negative" in {
      falling.sum shouldBe -1
      falling.falls shouldBe true
      rising.sum shouldBe 1
      rising.falls shouldBe false
      ExemptionSlack.Cut("none", Set("a.X")).sum shouldBe -1
    }

    "say its effect: its removed classes, each other class's change but a zero, and the sum" in {
      falling.effect shouldBe "class -2, `Holder` +1: sum -1"
      rising.effect shouldBe "class -1, `Holder` +2: sum +1"
      ExemptionSlack.Cut("x", Set("a.X"), Seq("a new holder" -> 0, "a.Other" -> -2)).effect shouldBe
        "class -1, `Other` -2: sum -3"
      ExemptionSlack.Cut("x", Set.empty, Seq("a described holder" -> 1)).effect shouldBe "class -0, a described holder +1: sum +1"
    }
  }

  "a slack" should {
    "suggest every cut whose sum falls and withhold the others when it has no fold" in {
      val s = slack(Seq(falling, rising))
      s.suggested shouldBe Seq(falling)
      s.withheld shouldBe Seq(rising)
      s.folds shouldBe false
      (s.after, s.sum) shouldBe ((8, -1))
    }

    "suggest the fold alone when its sum falls, as it subsumes the rest, and withhold nothing" in {
      val s = slack(Seq(falling, rising), Some(folded))
      s.suggested shouldBe Seq(folded)
      s.withheld shouldBe Nil
      s.folds shouldBe true
      (s.after, s.sum) shouldBe ((0, -4))
    }

    "withhold a fold whose sum does not fall, after the cuts that do not" in {
      val flat = ExemptionSlack.Cut("fold the class away", Set("a.X"), Seq("a.Holder" -> 3))
      val s = slack(Seq(falling, rising), Some(flat))
      s.suggested shouldBe Seq(falling)
      s.withheld shouldBe Seq(rising, flat)
      s.folds shouldBe false
    }
  }

  "the target a binary name counts as" should {
    val graph = Graph(
      Seq(Type("a.Asker", "m", false), Type("a.Store", "m", false), Type("a.Port", "m", true), Type("a.Adapter", "m", false)),
      Set.empty,
      supertypes = Map("a.Adapter" -> Set("a.Port")))
    val exemptions = Exemptions.parse(
      Seq(
        "# kind\tpattern\tvalue\towner\twhy",
        "contract\ta.Asker\titems\towner\tthe items contract",
        "member\ta.Store\titems\towner\tstore"))
    def resolve(targets: Set[String], binary: String, e: Exemptions = exemptions) =
      ExemptionSlack.target("a.Asker", targets, graph, e, b => Some(b.takeWhile(_ != '$')))(binary)

    "be the class's top-level class when that is a held target, and none for the class itself" in {
      resolve(Set("a.Store"), "a.Store$Inner") shouldBe Some("a.Store")
      resolve(Set("a.Store"), "a.Asker$Anon") shouldBe None
    }

    "be the contract it is a member of when that is held, and none when it is not" in {
      resolve(Set("contract:items"), "a.Store") shouldBe Some("contract:items")
      resolve(Set("a.Other"), "a.Store") shouldBe None
    }

    "be the held target it is a supertype of" in {
      resolve(Set("a.Adapter"), "a.Port") shouldBe Some("a.Adapter")
      resolve(Set("a.Store"), "a.Port") shouldBe None
    }
  }
}
