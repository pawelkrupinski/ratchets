package ratchets.bytecode

import org.scalatest.matchers.should.Matchers
import org.scalatest.wordspec.AnyWordSpec
import ratchets.TestRules

/** The `repeat-reads` chains of a class-file fixture (ratchets.bytecode.branchfixture) reading one entry twice, on
  * exclusive branches or on one path: two reads are a repeat only when one run executes both, as the method's
  * control-flow graph tells (2026-12-25: a consumer excepted rows whose two reads sat in two arms of one `match`), or
  * a combinator's alternatives (2026-12-25: the two lambdas of one `fold`).
  */
class BranchChainSpec extends AnyWordSpec with Matchers {

  private lazy val rows: Map[String, Int] = {
    val directory = "jvm/src/test/scala/ratchets/bytecode/branchfixture"
    val path = s"$directory/Calls.scala"
    val sources = Seq(
      MixedEffects.Source(path, CouplingFixtures.compiled("ratchets.bytecode.branchfixture")),
      MixedEffects.Source(s"$directory/repo/Store.scala", CouplingFixtures.compiled("ratchets.bytecode.branchfixture.repo")))
    val rules = MixedEffects.Rules(adapters = Seq("**/repo/**"), roots = Seq("**/Main.scala"), knowledge = TestRules.knowledge)
    val sites = FixtureChains.sitesOf(sources, rules)
    sites.count(_.entry.endsWith("Store#find")) should be >= 10
    FixtureChains.repeatRows(path, sites).toMap
  }

  "two reads of one entry on exclusive branches" should {
    "be no repeat on an if's two sides" in {
      rows.get("Arms.ifElse") shouldBe None
    }

    "be no repeat in two arms of a switch, dense or sparse" in {
      rows.get("Arms.dense") shouldBe None
      rows.get("Arms.sparse") shouldBe None
    }

    "be no repeat in lambdas built in two arms of a match" in {
      rows.get("Arms.lambdaArms") shouldBe None
    }

    "be no repeat through two callees called from two arms of a match" in {
      rows.get("Arms.matchArms") shouldBe None
    }

    "be no repeat in the two lambdas of one fold, on two lines or one" in {
      rows.get("Arms.foldSides") shouldBe None
      rows.get("Arms.foldOneLine") shouldBe None
      rows.get("Arms.optionFold") shouldBe None
      rows.get("Arms.tryFold") shouldBe None
    }

    "be no repeat in a future's two-function transform: the success function or the failure's" in {
      rows.get("Arms.transformed") shouldBe None
    }

    "be no repeat in two arms of a match inside one lambda" in {
      rows.get("Arms.matchInLambda") shouldBe None
    }
  }

  "reads of two different entries" should {
    "be no repeat" in {
      rows.get("Joined.twoEntries") shouldBe None
    }
  }

  "two reads of one entry one run makes both of" should {
    "repeat in a switch arm followed by a read after the switch" in {
      rows.get("Joined.afterSwitch") shouldBe Some(2)
    }

    "repeat when the second read follows the branch holding the first" in {
      rows.get("Joined.afterBranch") shouldBe Some(2)
    }

    "repeat in lambdas handed to two calls, a map then a flatMap" in {
      rows.get("Joined.mapThenFlatMap") shouldBe Some(2)
    }

    "repeat in a side of each of two folds" in {
      rows.get("Joined.twoFolds") shouldBe Some(2)
    }

    "repeat when a loop's turns take both sides of an if" in {
      rows.get("Joined.inLoop") shouldBe Some(2)
    }

    "repeat in two calls on one line, each reaching a read" in {
      rows.get("Joined.oneLine") shouldBe Some(2)
    }

    "repeat in a read after a call that reaches one" in {
      rows.get("Joined.viaWrapper") shouldBe Some(2)
    }

    "repeat when a try's read throws to a handler reading again" in {
      rows.get("Joined.retried") shouldBe Some(2)
    }
  }
}
