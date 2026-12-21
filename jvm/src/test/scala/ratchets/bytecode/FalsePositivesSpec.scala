package ratchets.bytecode

import java.nio.file.Files

import org.scalatest.matchers.should.Matchers
import org.scalatest.wordspec.AnyWordSpec
import ratchets.{LibraryTree, TestRules}
import ratchets.quality.{MixedMethods, MixedSite, QualityReport}

/** The `mixed` and `clock-reads` measures over their false-positive pairs (falsepositivefixture/FalsePositives.scala,
  * compiled into this test configuration): the effect sites read from the pairs' class files, the methods from their
  * source. Every method marked `// must count: <kind>` is a row of that kind, every one marked `// must not count: <kind>`
  * is none: one pair a false positive a measure once counted, the shape and its twin.
  */
class FalsePositivesSpec extends AnyWordSpec with Matchers {

  private val fixture = "ratchets.bytecode.falsepositivefixture"
  private val path = "jvm/src/test/scala/ratchets/bytecode/falsepositivefixture/FalsePositives.scala"
  private lazy val source = new String(Files.readAllBytes(LibraryTree.file(path)), "UTF-8")
  private val rules = MixedEffects.Rules(
    adapters = Seq("**/no-adapter/**"),
    roots = Nil,
    taskArmers = Set(s"$fixture.ChangeFeed#watch"),
    knowledge = TestRules.knowledge,
    siteRules = MixedEffects.SiteRule.values.toSet)
  // through the effect sites file's rows, as `sbt effectSites` hands them to the quality report
  private def sitesUnder(rules: MixedEffects.Rules): Seq[MixedSite] =
    MixedMethods.sites(MixedEffects.sites(Seq(MixedEffects.Source(path, CouplingFixtures.compiled(fixture))), rules).map(_.row))
  private lazy val measured = QualityReport.measure(Seq(QualityReport.SourceFile(path, source)))

  /** Each kind's rows over the fixture under `rules`, by key. */
  private def countedUnder(rules: MixedEffects.Rules): Map[String, Set[String]] = {
    val sites = sitesUnder(rules)
    Map(
      "mixed" -> MixedMethods.of(measured, sites, threshold = 3).map(_.key).toSet,
      "clock-reads" -> MixedMethods.clockReads(measured, sites, MixedMethods.rereadLines(path, source)).map(_._1).toSet
    )
  }
  private lazy val counted = countedUnder(rules)

  /** A marker ends a def line: `def f(...): T = { // must count: mixed`. */
  private val Marker = "^\\s+def .*// must (not )?count: (\\S+)$".r

  /** Every marker: (the marked method's key, its kind, whether it must count). */
  private lazy val markers: Seq[(String, String, Boolean)] =
    source.linesIterator.zipWithIndex.toSeq.flatMap { case (text, i) =>
      Marker.findFirstMatchIn(text).map { m =>
        val key = measured(path).find(_.method.startLine == i + 1).map(_.key).getOrElse(fail(s"line ${i + 1}: no def"))
        (key, m.group(2), m.group(1) == null)
      }
    }

  "the fixture" should {
    "hold a pair, a shape that must count and one that must not, for each kind" in {
      markers.groupBy(_._2).map { case (kind, ms) => kind -> ms.map(_._3).toSet } shouldBe
        Map("mixed" -> Set(true, false), "clock-reads" -> Set(true, false))
    }
  }

  "every marked method" should {
    "count exactly as its marker says" in {
      val wrong = markers.collect {
        case (key, kind, must) if counted(kind)(key) != must =>
          s"$key ${if (must) "must count" else "must not count"} as $kind"
      }
      wrong shouldBe empty
    }
  }

  "the site rules" should {
    "be the default's sites when the rules name none: the three shapes they take away still count" in {
      val byDefault = countedUnder(rules.copy(siteRules = Set.empty))
      val key = (name: String) => s"$path:$name"
      Seq("Kept.armed", "Watching.watched").filterNot(byDefault("clock-reads").map(_.stripPrefix(s"$path:")).contains) shouldBe empty
      byDefault("mixed") should contain(key("Built.later"))
    }
  }
}
