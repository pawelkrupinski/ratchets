package ratchets.bytecode

import ratchets.bytecode.Coupling.{Graph, Type}
import ratchets.bytecode.ExemptionStatus.{Measure, Status, Verdict}
import org.scalatest.flatspec.AnyFlatSpec
import org.scalatest.matchers.should.Matchers

/** What each exemption row of the coupling table is worth, over a hand-built graph: `big.Hub` (module app) uses ten
  * collaborators of ten packages (module lib) and sixteen data types, one data type uses ten others, `small.Tiny` uses
  * one collaborator (as does `small.Other`), `web.App` uses three (`web.Page` none), `lonely` is a package of eight
  * concrete classes nothing uses, `iface` one of eight interfaces,
  * `solo` a module nothing depends on.
  */
class ExemptionStatusSpec extends AnyFlatSpec with Matchers {

  private val leaves = (1 to 10).map(n => s"leaf$n.Leaf")
  private val dataTypes = (1 to 16).map(n => s"shape.Shape$n")
  private val lonely = (1 to 8).map(n => s"lonely.Impl$n")
  private val interfaces = (1 to 8).map(n => s"iface.Port$n")

  private val types =
    Seq(Type("big.Hub", "app", false), Type("small.Tiny", "app", false), Type("small.Other", "app", false)) ++
      Seq(Type("web.App", "app", false), Type("web.Page", "app", false)) ++
      leaves.map(Type(_, "lib", false)) ++ dataTypes.map(Type(_, "lib", false)) ++
      lonely.map(Type(_, "solo", false)) ++ interfaces.map(Type(_, "solo", true))

  private val graph = Graph(
    types,
    (leaves ++ dataTypes).map("big.Hub" -> _).toSet + ("small.Tiny" -> "leaf1.Leaf") + ("small.Other" -> "leaf1.Leaf") ++
      leaves.take(3).map("web.App" -> _) ++
      dataTypes.drop(1).take(10).map("shape.Shape1" -> _),
    data = dataTypes.toSet
  )
  private val measured =
    DataCoupling.Measured(graph, types.map(_.name).filterNot(graph.data).toSet, graph.known)

  private def statusOf(row: String): Status = {
    val exemptions = Exemptions.parse(Seq(row))
    val all = ExemptionStatus.statuses(Measure(graph, measured, DataCoupling.all(measured, exemptions)), exemptions)
    all.size shouldBe 1
    all.head
  }

  private def statusesOf(rows: String*): Seq[Status] = {
    val exemptions = Exemptions.parse(rows)
    ExemptionStatus.statuses(Measure(graph, measured, DataCoupling.all(measured, exemptions)), exemptions)
  }

  private def verdict(kind: String, subject: String): Verdict =
    statusOf(s"$kind\t$subject\t2026-12-21\tthe row under test\texempt").verdict

  "a class row" should "be live past the fan-out limit, stale within it, and gone for a class that is not there" in {
    verdict("class", "big.Hub") shouldBe Verdict.Live
    statusOf("class\tbig.Hub\t2026-12-21\tthe hub\texempt").measured shouldBe Some(10)
    val tiny = statusOf("class\tsmall.Tiny\t2026-12-21\tthe tiny\texempt")
    tiny.verdict shouldBe Verdict.Stale
    tiny.refusal shouldBe Some("stale exemption: class small.Tiny measured 1 <= limit 9; delete the row")
    val gone = statusOf("class\tbig.Removed\t2026-12-21\tthe removed\texempt")
    gone.verdict shouldBe Verdict.Gone
    gone.refusal.get should include("names nothing in the code (gone")
  }

  "a registry or config row" should "be judged by the worst class its pattern names" in {
    verdict("registry", "big.*") shouldBe Verdict.Live
    verdict("registry", "small.*") shouldBe Verdict.Stale
    verdict("config", "big.*") shouldBe Verdict.Live
    verdict("config", "nowhere.*") shouldBe Verdict.Gone
  }

  "a root row" should "be live while taking it away changes a row, stale when it changes none, gone for no match" in {
    verdict("root", "big.Hub") shouldBe Verdict.Live
    verdict("root", "nowhere.Main") shouldBe Verdict.Gone
  }

  it should "be live while it keeps its package's Ce at 0, a rise within the new-package limit the ratchet still refuses" in {
    val app = statusOf("root\tweb.App\t2026-12-21\tthe web wiring\texempt")
    app.verdict shouldBe Verdict.Live
    app.note should include("ce web 0 -> 3")
    app.refusal shouldBe None
  }

  it should "be stale, and refused, when taking it away adds and raises no row" in {
    val tiny = statusOf("root\tsmall.Tiny\t2026-12-21\tnot a root any more\texempt")
    tiny.verdict shouldBe Verdict.Stale
    tiny.refusal.get should include("exempts nothing (taking the row away adds or raises no row of the measure)")
  }

  "two rows whose effects interact" should "not both be stale when taking both away raises a row" in {
    val both = statusesOf(
      "root\tweb.App\t2026-12-21\tthe web wiring\texempt",
      "root\tweb.A*\t2026-12-21\tthe web package's wiring, again\texempt"
    )
    both.map(_.verdict) shouldBe Seq(Verdict.Stale, Verdict.Live)
    both.last.note should include("with the 1 stale rows before it raises ce web 0 -> 3")
  }

  they should "all be stale when taking them away together raises nothing" in {
    val both = statusesOf(
      "root\tsmall.Tiny\t2026-12-21\tnot a root any more\texempt",
      "class\tsmall.Tiny\t2026-12-21\tthe tiny\texempt"
    )
    both.map(_.verdict) shouldBe Seq(Verdict.Stale, Verdict.Stale)
    ExemptionStatus.exitCode(both) shouldBe 1
  }

  "a package or foundation row" should "be judged by the distance of the packages it names" in {
    statusOf("package\tlonely\t2026-12-21\tthe lonely\texempt").measured shouldBe Some(100)
    verdict("package", "lonely") shouldBe Verdict.Live
    verdict("foundation", "iface") shouldBe Verdict.Stale
    verdict("package", "nowhere") shouldBe Verdict.Gone
    val small = statusOf("package\tsmall\t2026-12-21\ttoo few types\texempt")
    small.verdict shouldBe Verdict.Stale
    small.refusal.get should include("fewer than 8 types")
  }

  "a data row" should "be judged by its own rule's value" in {
    verdict("logic-fanout", "big.Hub") shouldBe Verdict.Live
    verdict("datafanout", "big.Hub") shouldBe Verdict.Live
    verdict("databag", "shape.Shape1") shouldBe Verdict.Live
    verdict("datafanout", "small.Tiny") shouldBe Verdict.Stale
    verdict("logic-fanout", "small.Tiny") shouldBe Verdict.Stale
    verdict("collaborator-distance", "lonely") shouldBe Verdict.Live
    verdict("collaborator-distance", "iface") shouldBe Verdict.Stale
    verdict("databag", "big.Removed") shouldBe Verdict.Gone
    statusOf("datafanout\tshape.Shape2\t2026-12-21\ta data type: no datafanout value\texempt").refusal.get should include("exempts nothing")
    verdict("collaborator-distance", "small") shouldBe Verdict.Stale
  }

  "a ce row" should "be live past the new-package limit and stale within it" in {
    statusOf("ce\tbig\t2026-12-21\tthe hub's area\t12").measured shouldBe Some(11)
    verdict("ce", "big") shouldBe Verdict.Live
    verdict("ce", "small") shouldBe Verdict.Stale
    verdict("ce", "nowhere") shouldBe Verdict.Gone
  }

  "a ce-foundation row" should "be live while it lowers a package's Ce and stale when it lowers none" in {
    verdict("ce-foundation", "leaf2") shouldBe Verdict.Live
    verdict("ce-foundation", "iface") shouldBe Verdict.Stale
    verdict("ce-foundation", "nowhere") shouldBe Verdict.Gone
  }

  "a module-foundation row" should "be live while other modules reference it and stale when none does" in {
    statusOf("module-foundation\tlib\t2026-12-21\tthe base\texempt").measured shouldBe Some(31)
    verdict("module-foundation", "lib") shouldBe Verdict.Live
    verdict("module-foundation", "solo") shouldBe Verdict.Stale
    verdict("module-foundation", "nowhere") shouldBe Verdict.Gone
  }

  "a module-pair row" should "be live while the modules have an edge and gone when they have none" in {
    verdict("module-pair", "app->lib") shouldBe Verdict.Live
    verdict("module-pair", "lib->app") shouldBe Verdict.Gone
    verdict("module-pair", "app") shouldBe Verdict.Gone
  }

  "a contract row" should "be no limit exemption, never refused" in {
    val rows = Seq(
      "contract\tbig.Hub\t2026-12-21\ta declared contract\tleaves",
      "member\tleaf1.Leaf\t2026-12-21\ta member\tleaves",
      "contract-size\tleaves\t2026-12-21\tgrandfathered\t1"
    )
    val exemptions = Exemptions.parse(rows)
    val all = ExemptionStatus.statuses(Measure(graph, measured, DataCoupling.all(measured, exemptions)), exemptions)
    all.map(_.verdict) shouldBe Seq.fill(3)(Verdict.NotJudged)
    ExemptionStatus.exitCode(all) shouldBe 0
  }

  "every kind a table accepts" should "have a verdict: judged or named not judged" in {
    val rowFor = Map(
      "class" -> "big.Hub", "registry" -> "big.*", "config" -> "big.*", "root" -> "big.Hub", "foundation" -> "iface",
      "package" -> "lonely", "logic-fanout" -> "big.Hub", "datafanout" -> "big.Hub", "databag" -> "shape.Shape1",
      "collaborator-distance" -> "lonely", "ce" -> "big", "ce-foundation" -> "iface", "module-foundation" -> "solo",
      "module-pair" -> "app->lib"
    )
    (rowFor.keySet ++ ExemptionStatus.NotJudgedKinds) shouldBe Exemptions.AllKinds
    rowFor.foreach { case (kind, subject) => noException should be thrownBy verdict(kind, subject) }
  }

  "the exit code" should "be 0 for live rows, 1 for a stale or gone row, 2 when nothing could be measured" in {
    def all(rows: String*) = {
      val exemptions = Exemptions.parse(rows)
      ExemptionStatus.statuses(Measure(graph, measured, DataCoupling.all(measured, exemptions)), exemptions)
    }
    ExemptionStatus.exitCode(all("class\tbig.Hub\t2026-12-21\tthe hub\texempt")) shouldBe 0
    ExemptionStatus.exitCode(all("class\tbig.Hub\t2026-12-21\tthe hub\texempt", "class\tsmall.Tiny\t2026-12-21\tt\texempt")) shouldBe 1
    ExemptionStatus.exitCode(all("class\tbig.Gone\t2026-12-21\tgone\texempt")) shouldBe 1
    val empty = Graph(Nil, Set.empty)
    val none = Exemptions.parse(Seq("class\tbig.Hub\t2026-12-21\tthe hub\texempt"))
    val unread = ExemptionStatus.statuses(Measure(empty, DataCoupling.Measured(empty, Set.empty, Set.empty), Nil), none)
    unread.map(_.verdict) shouldBe Seq(Verdict.Unmeasured)
    ExemptionStatus.exitCode(unread) shouldBe 2
  }

  "the exempted file" should "hold kind, subject, measured, limit and verdict a line" in {
    statusOf("class\tbig.Hub\t2026-12-21\tthe hub\texempt").line shouldBe "class\tbig.Hub\t10\t9\tlive"
    ExemptionStatus.lines(Seq(statusOf("module-pair\tapp->lib\t2026-12-21\tthe pair\texempt"))).last should endWith("\t\tlive")
  }
  "a graph with no class" should "leave each row unmeasured, a contract row not judged, and the exit code 2" in {
    val rows = Exemptions.parse(
      Seq(
        "class\tbig.Hub\t2026-12-21\tthe hub\texempt",
        "contract\tbig.*\t2026-12-21\tthe contract\tcore",
        "member\tleaf1.Leaf\t2026-12-21\ta member\tcore"))
    val empty = Graph(Nil, Set.empty)
    val all = ExemptionStatus.statuses(
      Measure(empty, DataCoupling.Measured(empty, Set.empty, empty.known), Nil),
      rows)
    all.map(_.verdict) shouldBe Seq(Verdict.Unmeasured, Verdict.NotJudged, Verdict.NotJudged)
    all.head.refusal shouldBe Some(
      "cannot measure exemption: class big.Hub (the graph has no class: the class files were not read)")
    all(1).refusal shouldBe None
    ExemptionStatus.exitCode(all) shouldBe 2
    ExemptionStatus.refusals(all) shouldBe all.head.refusal.toSeq
  }

  "a collaborator-distance row naming no package" should "be gone, saying so" in {
    val status = statusOf("collaborator-distance\tnowhere\t2026-12-21\tno such package\texempt")
    (status.verdict, status.note) shouldBe ((Verdict.Gone, "no such package"))
    val missingClass = statusOf("datafanout\tnowhere.Missing\t2026-12-21\tno such class\texempt")
    (missingClass.verdict, missingClass.note) shouldBe ((Verdict.Gone, "no such class"))
  }
  "a row of a kind no measure reads" should "be refused, naming the kind, when the table is built past the parser" in {
    val rows = Exemptions(Seq(Exemption("bogus", "big.Hub", "exempt", "owner", "why")))
    val refused = intercept[IllegalArgumentException](
      ExemptionStatus.statuses(Measure(graph, measured, DataCoupling.all(measured, rows)), rows))
    refused.getMessage shouldBe "no exemption verdict for kind `bogus`"
  }
}
