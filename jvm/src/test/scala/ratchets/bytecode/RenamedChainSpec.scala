package ratchets.bytecode

import java.nio.file.Files

import org.scalatest.matchers.should.Matchers
import org.scalatest.wordspec.AnyWordSpec
import ratchets.{LibraryTree, TestRules}
import ratchets.quality.{MixedMethods, QualityReport}

/** The `repeat-reads` and `clock-reads` chains of a class-file fixture whose two copies (ratchets.bytecode.renamefixture
  * `plain` and `prefixed`) differ only in one class's NAME: a rename changes no behaviour, so it moves no row. The effect
  * index records ONE path a call reaches IO through, picked in a hash order of the methods' names; the chain must not
  * hang on which (2026-12-25: renaming a service `Repo<Name>` moved a consumer's rows).
  */
class RenamedChainSpec extends AnyWordSpec with Matchers {

  private def repeatRows(variant: String): Seq[(String, Int)] = {
    val fixture = s"ratchets.bytecode.renamefixture.$variant"
    val directory = s"jvm/src/test/scala/ratchets/bytecode/renamefixture/$variant"
    val path = s"$directory/Calls.scala"
    val sources = Seq(
      MixedEffects.Source(path, CouplingFixtures.compiled(fixture)),
      MixedEffects.Source(
        "jvm/src/test/scala/ratchets/bytecode/renamefixture/repo/Store.scala",
        CouplingFixtures.compiled("ratchets.bytecode.renamefixture.repo")))
    val rules = MixedEffects.Rules(
      adapters = Seq("**/repo/**"),
      roots = Seq("**/Main.scala"),
      routeBuilderPrefixes = Seq(s"$fixture."),
      knowledge = TestRules.knowledge)
    val sites = MixedMethods.sites(MixedEffects.sites(sources, rules).map(_.row))
    sites should not be empty
    val measured = QualityReport.measure(Seq(QualityReport.SourceFile(path, Files.readString(LibraryTree.file(path)))))
    MixedMethods.repeatReads(measured, sites).map { case (key, n) => key.substring(key.lastIndexOf(':') + 1) -> n }
  }

  "a repeat-reads chain" should {
    "reach every read of a called service, whichever path the effect index recorded for the call" in {
      repeatRows("plain") shouldBe Seq("Caller.run" -> 2)
    }

    "keep its row when the service class is only renamed" in {
      repeatRows("prefixed") shouldBe repeatRows("plain")
    }
  }
}
