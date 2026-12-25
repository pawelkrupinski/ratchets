package ratchets.bytecode

import java.nio.file.Files

import org.scalatest.matchers.should.Matchers
import org.scalatest.wordspec.AnyWordSpec
import ratchets.{LibraryTree, TestRules}
import ratchets.quality.{MixedMethods, QualityReport}

/** The `repeat-reads` chains of a class-file fixture (ratchets.bytecode.branchfixture) reading one entry twice, on
  * exclusive branches or on one path: two reads are a repeat only when one run executes both, as the method's
  * control-flow graph tells (2026-12-25: a consumer excepted rows whose two reads sat in two arms of one `match`).
  */
class BranchChainSpec extends AnyWordSpec with Matchers {

  private lazy val rows: Map[String, Int] = {
    val directory = "jvm/src/test/scala/ratchets/bytecode/branchfixture"
    val path = s"$directory/Calls.scala"
    val sources = Seq(
      MixedEffects.Source(path, CouplingFixtures.compiled("ratchets.bytecode.branchfixture")),
      MixedEffects.Source(s"$directory/repo/Store.scala", CouplingFixtures.compiled("ratchets.bytecode.branchfixture.repo")))
    val rules = MixedEffects.Rules(adapters = Seq("**/repo/**"), roots = Seq("**/Main.scala"), knowledge = TestRules.knowledge)
    val sites = MixedMethods.sites(MixedEffects.sites(sources, rules).map(_.row))
    sites.count(_.entry.endsWith("Store#find")) should be >= 10
    val measured = QualityReport.measure(Seq(QualityReport.SourceFile(path, Files.readString(LibraryTree.file(path)))))
    MixedMethods.repeatReads(measured, sites).map { case (key, n) => key.substring(key.lastIndexOf(':') + 1) -> n }.toMap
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
  }

  "two reads of one entry one run makes both of" should {
    "repeat in a switch arm followed by a read after the switch" in {
      rows.get("Joined.afterSwitch") shouldBe Some(2)
    }

    "repeat when the second read follows the branch holding the first" in {
      rows.get("Joined.afterBranch") shouldBe Some(2)
    }

    "repeat in the two lambdas of a fold, both built on every run" in {
      rows.get("Joined.foldSides") shouldBe Some(2)
    }

    "repeat when a loop's turns take both sides of an if" in {
      rows.get("Joined.inLoop") shouldBe Some(2)
    }

    "repeat when a try's read throws to a handler reading again" in {
      rows.get("Joined.retried") shouldBe Some(2)
    }
  }
}
