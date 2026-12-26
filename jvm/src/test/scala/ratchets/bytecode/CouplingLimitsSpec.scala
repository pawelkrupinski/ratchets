package ratchets.bytecode

import java.nio.file.{Path, Paths}
import org.scalatest.flatspec.AnyFlatSpec
import org.scalatest.matchers.should.Matchers
import ratchets.bytecode.CouplingBaseline.Limits

/** `limits.tsv` names every limit the coupling code reads, found by reflection over the code, not by a list. */
class CouplingLimitsSpec extends AnyFlatSpec with Matchers {

  // the JDK types the expectations compare, which carry no CanEqual of their own
  private given CanEqual[Path, Path] = CanEqual.derived
  private given CanEqual[Class[?], Class[Int]] = CanEqual.derived

  private val written = CouplingLimits.rows().map(_.split("\t", -1).toSeq)
  private def names(section: String) = written.filter(_.head == section).map(_(1)).toSet
  private def kebab(constant: String) = constant.replaceAll("([a-z])([A-Z])", "$1-$2").toLowerCase

  /** The no-argument Int members of a Scala object whose name ends in one of `suffixes`. */
  private def constants(module: AnyRef, suffixes: Seq[String]): Seq[String] =
    module.getClass.getMethods.toSeq
      .filter(m => m.getParameterCount == 0 && m.getReturnType == classOf[Int])
      .map(_.getName)
      .filter(name => suffixes.exists(name.endsWith))
      .sorted

  "limits.tsv" should "hold every limit and cut constant of Coupling and DataCoupling" in {
    val limitConstants = constants(Coupling, Seq("Limit", "MinTypes")) ++ constants(DataCoupling, Seq("Limit", "Cut"))
    limitConstants.size should be >= 8
    val wanted = limitConstants.map(n => kebab(n.stripPrefix("Default").replaceAll("Limit$", "")))
    // spelled as the baseline rows spell them (`FanOut` is `fanout`, `DataFanOut` is `datafanout`)
    val spelled = wanted.map(_.replace("fan-out", "fanout").replace("data-bag", "databag").replace("data-fanout", "datafanout"))
    (spelled.toSet -- names("limit")) shouldBe Set.empty[String]
  }

  it should "hold every measure constant" in {
    val measures = constants(Coupling, Seq("Measure")) ++ constants(DataCoupling, Seq("Measure"))
    measures.size should be >= 3
    names("measure") should have size measures.size.toLong
  }

  it should "hold every field of the consumer's Limits" in {
    val fields = Limits().productElementNames.toSeq
    fields.size shouldBe 4
    val spelled = fields.map(kebab).map(_.replace("fan-out", "fanout"))
    (spelled.toSet -- names("limit")) shouldBe Set.empty[String]
  }

  it should "hold every limit row of both baselines and every row kind of the header" in {
    val limitRows = CouplingBaseline.baselineRows(Coupling.Graph(Nil, Set.empty)).filter(_.startsWith("limit\t")) ++
      DataCoupling.baselineRows(Nil, Exemptions.empty).filter(_.startsWith("limit\t"))
    limitRows.size should be >= 10
    val all = names("limit") ++ names("measure")
    limitRows.map(_.split("\t")(1)).toSet -- all shouldBe Set.empty[String]
    names("kind") should contain allOf ("limit", "module-edge", "fanout", "distance", "logic-fanout", "collaborator-distance", "rank-violation")
  }

  it should "name exactly the row kinds the coupling baseline holds, no word of the header's prose" in {
    // what CouplingBaseline.baselineRows and DataCoupling.baselineRows write, plus distance-cap (bin/coupling_ratchet.py update)
    names("kind") shouldBe Set("limit", "module-edge", "cycle-edge", "ce", "fanout", "distance", "distance-cap",
      "layer-violation", "rank-violation", "logic-fanout", "datafanout", "databag", "collaborator-distance")
  }

  it should "hold every kind the measure's code writes, and the header document each one" in {
    val source = new String(java.nio.file.Files.readAllBytes(
      ratchets.LibraryTree.file("jvm/src/main/scala/ratchets/bytecode/CouplingBaseline.scala")), java.nio.charset.StandardCharsets.UTF_8)
    val written = "s\"([a-z-]+)\\\\t".r.findAllMatchIn(source).map(_.group(1)).toSet ++ Exemptions.DataKinds
    written.size should be >= 10
    (written -- names("kind")) shouldBe Set.empty[String]
    val entries = CouplingBaseline.BaselineHeader.filter(_.matches("#   \\S.*")).map(_.drop(4).replaceAll("<[^>]*>", ""))
    names("kind").filterNot(kind => entries.exists(s"(^|[ ,])\\Q$kind\\E([ ,:]|$$)".r.findFirstIn(_).isDefined)) shouldBe Set.empty[String]
  }

  it should "say setting for a limit the consumer changed and default otherwise" in {
    CouplingLimits.rows(Limits(fanOut = 12)).filter(_.startsWith("limit\tfanout\t")) shouldBe Seq("limit\tfanout\t12\tsetting")
    CouplingLimits.rows().filter(_.startsWith("limit\tfanout\t")) shouldBe Seq("limit\tfanout\t9\tdefault")
  }

  it should "sit beside the fan-outs output, else beside the rows output" in {
    CouplingLimits.target(Paths.get("a/rows"), Some(Paths.get("d/fanouts"))) shouldBe Paths.get("d/limits.tsv")
    CouplingLimits.target(Paths.get("a/rows"), None) shouldBe Paths.get("a/limits.tsv")
  }
}
