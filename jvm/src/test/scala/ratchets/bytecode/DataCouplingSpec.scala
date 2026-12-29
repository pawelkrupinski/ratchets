package ratchets.bytecode

import ratchets.bytecode.Coupling.{Graph, Type}
import ratchets.bytecode.DataCoupling.{Measured, Row, SourceShape}
import org.scalatest.flatspec.AnyFlatSpec
import org.scalatest.matchers.should.Matchers
import ratchets.LibraryTree

import java.nio.file.Files

/** The data rules (project/DataCoupling.scala) and how they tell written code from a macro's
  * (project/WrittenCode.scala), the latter over the class files and the source of one fixture
  * (couplingfixture/written).
  */
class DataCouplingSpec extends AnyFlatSpec with Matchers {

  // ── written or generated ──

  private val written = "ratchets.bytecode.couplingfixture.written"
  private lazy val source = new WrittenCode.Source(
    Files.readString(LibraryTree.file("jvm/src/test/scala/ratchets/bytecode/couplingfixture/written/Written.scala")))
  private lazy val compiled = CouplingFixtures.compiled(written)
  private def classesOf(name: String) =
    compiled.filter(c => c.name.stripPrefix(s"$written.").takeWhile(_ != '$') == name)
  private def logicOf(name: String): WrittenCode.Logic = WrittenCode.logic(source, classesOf(name))

  "a derived codec" should "be no written logic, though it compiles to more branches than the hand-written twin" in {
    def branches(name: String) = classesOf(name).flatMap(_.shape.methods).flatMap(_.branches).map(_.branches).sum
    branches("DerivedTicket") should be > 0
    logicOf("DerivedTicket") shouldBe WrittenCode.Logic(0, 0)
  }

  "written methods" should "count when they decide something, each decision once" in {
    logicOf("WrittenTicket").methods shouldBe 5 // not `titled`: building a copy decides nothing
    logicOf("WrittenTicket").decisions shouldBe 7
  }

  "a decision" should "be read from code alone: not a comment, a string, or a case class" in {
    val s = new WrittenCode.Source(
      "case class A(x: Int) // if\nval s = \"if && ||\"\nif (a && b) c /* match /* if */ */ else 'x'\ncase _ => 1")
    (1 to 4).map(s.decisionsOn) shouldBe Seq(0, 0, 2, 1)
  }

  "a source's wrapped values" should "be its value classes and opaque types" in {
    new WrittenCode.Source(
      "final case class Id(value: String) extends AnyVal\nopaque type Cents = Long\ncase class Pair(a: Int, b: Int)\n" +
        "class Port(x: Int) extends Runnable").values shouldBe Set("Id", "Cents")
  }

  it should "include the holder a top-level opaque type compiles into, unless the file puts more there" in {
    val fixture = "ratchets.bytecode.couplingfixture.opaques"
    def wrapped(file: String): Set[String] = {
      val text =
        Files.readString(LibraryTree.file(s"jvm/src/test/scala/ratchets/bytecode/couplingfixture/opaques/$file.scala"))
      val holder = s"$fixture.$file$$package"
      val classes = CouplingFixtures.compiled(fixture).filter(_.name.startsWith(holder))
      classes should not be empty
      WrittenCode.wrappedValues(new WrittenCode.Source(text), Set(holder), classes)
    }
    wrapped("ShelfId") shouldBe Set(s"$fixture.ShelfId$$package")
    wrapped("CrateId") shouldBe empty // a top-level function beside the alias
    wrapped("Labels") shouldBe empty // no opaque alias at all
  }

  // ── the rules, over a hand-built graph: `Desk` (a collaborator) uses `Store`, the record `Bag` and `Maths` ──

  private def names(prefix: String, n: Int): Seq[String] = (1 to n).map(i => s"app.$prefix$i")

  private def measured(
      uses: Set[(String, String)],
      collaborators: Set[String],
      logic: Map[String, WrittenCode.Logic] = Map.empty,
      namedBy: Map[String, Set[String]] = Map.empty,
      values: Set[String] = Set.empty,
      abstracts: Set[String] = Set.empty): Measured = {
    val all = uses.flatMap { case (a, b) => Set(a, b) } ++ collaborators ++ logic.keySet
    val graph = Graph(
      all.toSeq.sorted.map(n => Type(n, "common", abstracts(n))),
      uses,
      all -- collaborators,
      collaborators.map(_ -> "state: a var").toMap,
      Some(uses.filter(e => collaborators(e._2)))
    )
    val shapes = all.toSeq.map { n =>
      val written = uses.collect { case (`n`, to) => to.substring(to.lastIndexOf('.') + 1) }
      SourceShape(Set(n), namedBy.getOrElse(n, written), values.filter(_ == n), logic.filter(_._1 == n))
    }
    DataCoupling.measure(graph, shapes, verdict => uses.filter(e => verdict(e._2)), identity)
  }

  private def value(m: Measured, kind: String, key: String, e: Exemptions = Exemptions.empty): Option[Int] =
    DataCoupling.all(m, e).collectFirst { case Row(`kind`, `key`, v, _) => v }
  private def rows(m: Measured, e: Exemptions = Exemptions.empty): Seq[String] =
    DataCoupling.baselineRows(DataCoupling.all(m, e), e).filterNot(_.startsWith("limit\t"))
  private def classRows(m: Measured, e: Exemptions = Exemptions.empty): Seq[String] =
    rows(m, e).filterNot(_.startsWith("collaborator-distance\t"))
  private def exempt(kind: String, pattern: String, value: String = "exempt"): Exemptions =
    Exemptions(Seq(Exemption(kind, pattern, value, "core", "why", "")))

  "logic-fanout" should "count a data type holding more logic than data may, and only past the cut" in {
    val uses = Set("app.Desk" -> "app.Store", "app.Desk" -> "app.Maths", "app.Desk" -> "app.Light")
    val m = measured(
      uses,
      Set("app.Desk", "app.Store"),
      Map("app.Maths" -> WrittenCode.Logic(5, 0), "app.Light" -> WrittenCode.Logic(4, 9)))
    value(m, "logic-fanout", "app.Desk") shouldBe Some(2)
    value(m, "datafanout", "app.Desk") shouldBe Some(1)
    m.graph.collaboratorWhy("app.Maths") shouldBe "data type with logic: 5 deciding methods, 0 decisions"
    m.graph.data should contain("app.Light")
  }

  it should "freeze a class at 10 and none at 9" in {
    def at(n: Int) = measured(names("Store", n).map("app.Desk" -> _).toSet, names("Store", n).toSet + "app.Desk")
    classRows(at(9)) shouldBe empty
    classRows(at(10)) shouldBe Seq("logic-fanout\tapp.Desk\t10")
  }

  "datafanout" should "freeze a collaborator using 16 data types and none using 15" in {
    def at(n: Int) = measured(names("Record", n).map("app.Desk" -> _).toSet, Set("app.Desk"))
    classRows(at(15)) shouldBe empty
    classRows(at(16)) shouldBe Seq("datafanout\tapp.Desk\t16")
  }

  "databag" should "freeze a data type using 10 others and none using 9, a collaborator among them" in {
    def at(n: Int) = measured(names("Part", n).map("app.Bag" -> _).toSet, Set("app.Part1"))
    classRows(at(9)) shouldBe empty
    classRows(at(10)) shouldBe Seq("databag\tapp.Bag\t10")
  }

  "a use" should "count only when the class's source names the type: not one a derivation or inference reaches" in {
    val uses = names("Part", 12).map("app.Bag" -> _).toSet
    value(
      measured(uses, Set.empty, namedBy = Map("app.Bag" -> Set("Part1", "Part2"))),
      "databag",
      "app.Bag") shouldBe Some(2)
  }

  it should "count a wrapped value as the primitive it wraps" in {
    val uses = names("Id", 12).map("app.Bag" -> _).toSet
    value(measured(uses, Set.empty, values = names("Id", 12).toSet), "databag", "app.Bag") shouldBe Some(0)
  }

  "collaborator-distance" should "take abstractness over the collaborators, which the records do not dilute" in {
    // 4 ports and 4 services over 8 records, used from outside and using nothing: I 0, so D = 1 - A
    val (ports, services, records) = (names("Port", 4), names("Service", 4), names("Record", 8))
    val m = measured(
      (ports ++ services ++ records).map("web.page.Screen" -> _).toSet,
      (ports ++ services).toSet + "web.page.Screen",
      abstracts = ports.toSet)
    value(m, "collaborator-distance", "app") shouldBe Some(50)
    Coupling.packages(m.graph).find(_.name == "app").map(p => Coupling.hundredths(p.distance)) shouldBe Some(75)
  }

  // ── the exemptions ──

  private val wide = measured(names("Record", 16).map("app.DeskWiring" -> _).toSet, Set("app.DeskWiring"))

  "a composition root" should "be exempt by its own name, never by a pattern" in {
    classRows(wide, exempt("root", "app.DeskWiring")) shouldBe empty
    classRows(wide, exempt("root", "app.*Wiring")) shouldBe Seq("datafanout\tapp.DeskWiring\t16")
  }

  "a data rule's exemption" should "cover its own kind alone, to its own limit" in {
    classRows(wide, exempt("datafanout", "app.DeskWiring", "16")) shouldBe empty
    classRows(wide, exempt("datafanout", "app.DeskWiring", "15")) should have size 1
    classRows(wide, exempt("databag", "app.DeskWiring")) should have size 1
    an[IllegalArgumentException] should be thrownBy
      Exemptions.parse(Seq("datafanout\tapp.*\texempt\tcore\twhy\t2026-12-10"))
  }

  "a package exempt from the distance rule" should "be exempt from the collaborator distance" in {
    val m =
      measured(names("Service", 8).map("web.page.Screen" -> _).toSet, names("Service", 8).toSet + "web.page.Screen")
    rows(m) should contain("collaborator-distance\tapp\t100")
    rows(m, exempt("package", "app")).filter(_.startsWith("collaborator-distance\tapp\t")) shouldBe empty
    rows(m, exempt("collaborator-distance", "app")).filter(_.startsWith("collaborator-distance\tapp\t")) shouldBe empty
  }

  "a data type with logic, judged without an infrastructure set" should "be reasoned as one, the logic over the cut" in {
    val heavy = WrittenCode.Logic(DataCoupling.MethodCut + 1, 0)
    val light = WrittenCode.Logic(DataCoupling.MethodCut, DataCoupling.DecisionCut)
    DataCoupling.withLogic(Map("app.Old" -> "kept"), Map("app.Heavy" -> heavy, "app.Light" -> light)) shouldBe
      Map("app.Old" -> "kept", "app.Heavy" -> s"data type with logic: ${DataCoupling.MethodCut + 1} deciding methods, 0 decisions")
  }
}
