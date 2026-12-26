package ratchets.bytecode

import ratchets.bytecode.Coupling.{Graph, Type}
import org.scalatest.matchers.should.Matchers
import org.scalatest.wordspec.AnyWordSpec

/** A move's coupling measured before the move (project/CouplingSimulation.scala, `bin/coupling-report --simulate`): the
  * coupling report's functions over its graph with classes renamed into other packages, folded into another class, and
  * layer rows added, over a hand-built graph.
  */
class CouplingSimulationSpec extends AnyWordSpec with Matchers {

  private def t(name: String, isAbstract: Boolean = false) = Type(name, "api", isAbstract)

  // org.example.api.sends holds a store (abstract), the service over it, a validator every other area uses and a
  // helper; org.example.api is the composition root
  private val sends = "org.example.api.sends"
  private val graph = Graph(
    Seq(
      t("org.example.api.common.Id"),
      t(s"$sends.Store", isAbstract = true),
      t(s"$sends.Service"),
      t(s"$sends.Validator"),
      t(s"$sends.Helper"),
      t("org.example.api.payouts.Payouts"),
      t("org.example.api.invoices.Invoices"),
      t("org.example.api.ApiWiring")
    ),
    Set(
      s"$sends.Service" -> s"$sends.Store",
      s"$sends.Service" -> s"$sends.Validator",
      s"$sends.Service" -> s"$sends.Helper",
      s"$sends.Validator" -> "org.example.api.common.Id",
      "org.example.api.payouts.Payouts" -> s"$sends.Validator",
      "org.example.api.invoices.Invoices" -> s"$sends.Validator",
      "org.example.api.invoices.Invoices" -> s"$sends.Service",
      s"$sends.Helper" -> "org.example.api.common.Id",
      "org.example.api.ApiWiring" -> s"$sends.Service"
    ),
    rootPackage = "org.example"
  )
  private val table = Seq(
    "layer\t4\torg.example.api\tthe api",
    "rank\t0\torg.example.api.common\tvocabulary",
    "rank\t1\torg.example.api.sends\tsends",
    "rank\t1\torg.example.api.payouts\tpayouts",
    "rank\t1\torg.example.api.invoices\tinvoices",
    "rank\t2\torg.example.api\tthe composition root"
  )
  private val root = Exemptions(Seq(Exemption("root", "org.example.api.ApiWiring", "exempt", "core", "the root")))
  private def moves(lines: String*) = CouplingSimulation.Moves.parse(lines, graph)

  "a moves file" should {
    "rename each class it names, a pattern's every class, a fold under its host, and keep the layer rows" in {
      val m = moves(
        "# the validator leaves",
        s"$sends.Validator\torg.example.api.addresses",
        s"$sends.H*\tinto $sends.Service",
        "rank\t0\torg.example.api.addresses\tthe validators"
      )
      m.renames shouldBe Map(
        s"$sends.Validator" -> "org.example.api.addresses.Validator",
        s"$sends.Helper" -> s"$sends.Service")
      m.folds shouldBe Set(s"$sends.Helper")
      m.layerRows shouldBe Seq("rank\t0\torg.example.api.addresses\tthe validators")
      CouplingSimulation.renamed(m)(s"$sends.Validator$$") shouldBe "org.example.api.addresses.Validator$"
      CouplingSimulation.renamed(m)(s"$sends.Validator.Rule") shouldBe "org.example.api.addresses.Validator.Rule"
      CouplingSimulation.renamed(m)(s"$sends.Helper") shouldBe s"$sends.Service.Helper"
      CouplingSimulation.renamed(m)(s"$sends.Validators") shouldBe s"$sends.Validators"
    }

    "refuse a class no production class is, a host that is none, a row of no known shape and a file of no move" in {
      an[IllegalArgumentException] should be thrownBy moves(s"$sends.Nothing\torg.example.api.addresses")
      an[IllegalArgumentException] should be thrownBy moves(s"$sends.Helper\tinto $sends.Nothing")
      an[IllegalArgumentException] should be thrownBy moves(s"$sends.Helper")
      (the[IllegalArgumentException] thrownBy moves("# nothing")).getMessage should include("nothing to measure")
    }
  }

  "a moved graph" should {
    "measure the package a class leaves and the one it enters as the report would after the move, roots aside" in {
      val after = CouplingSimulation.moved(graph, moves(s"$sends.Validator\torg.example.api.addresses"))
      val byName = Coupling.packages(after, root.isRoot).map(p => p.name -> p).toMap
      val addresses = byName("org.example.api.addresses")
      (addresses.types, addresses.ca, addresses.ce) shouldBe ((1, 3, 1))
      (byName(sends).types, byName(sends).ca) shouldBe ((3, 1))
      byName.contains("org.example.api") shouldBe false
      after.known should contain("org.example.api.payouts.Payouts" -> "org.example.api.addresses.Validator")
    }
  }

  "a folded class" should {
    "give its host the union of both fan-outs, each collaborator once" in {
      val after = CouplingSimulation.moved(graph, moves(s"$sends.Service\tinto $sends.Helper"))
      Coupling.fans(after)(s"$sends.Helper")._2 shouldBe 3 // Store, Validator and Id; Service itself is gone
      after.byName.contains(s"$sends.Service") shouldBe false
      after.known should contain("org.example.api.invoices.Invoices" -> s"$sends.Helper")
    }
  }

  "a rank row" should {
    "replace the row ranking its package" in {
      CouplingSimulation.layered(table, Seq(s"rank\t2\t$sends\tmoved up"), "org.example").rankOf(sends) shouldBe Some(2)
    }
  }

  "the simulated rows" should {
    "be the ratchet's rows of the graph the move would leave" in {
      val m =
        moves(s"$sends.Validator\torg.example.api.addresses", "rank\t0\torg.example.api.addresses\tvalidators")
      val sim = CouplingSimulation.simulate(graph, table, root, m)
      sim.rowsAfter shouldBe CouplingBaseline.baselineRows(
        CouplingSimulation.moved(graph, m).copy(units = sim.layersAfter.units),
        layers = Some(sim.layersAfter),
        exemptions = root)
      sim.rowsAfter should contain("ce\torg.example.api.addresses\t1")
      sim.rowsBefore should not contain "ce\torg.example.api.addresses\t1"
    }
  }

  "the report" should {
    "show each changed package, the baseline rows that change, the cycles after and the affected fan-outs" in {
      val exemptions =
        Exemptions(root.rows :+ Exemption("class", s"$sends.Validator", "exempt", "core", "a validator"))
      val report = CouplingSimulation.report(
        graph,
        table,
        exemptions,
        moves(s"$sends.Validator\torg.example.api.addresses", "rank\t0\torg.example.api.addresses\tvalidators"))
      report should include("1 classes moved, 0 folded into another, 1 layer-table rows added.")
      report should include("| `org.example.api.addresses` | - -> 1 |")
      report should include("`ce` `org.example.api.addresses`: (none) -> 1")
      report should not include "`ce` `org.example.api.payouts`"
      report should include("## Package cycles after (0)")
      report should include(s"| `$sends.Validator` | `org.example.api.addresses.Validator` | 1 | exempt |")
      // without its rank row the new package has none in an ordered layer
      CouplingSimulation.report(graph, table, root, moves(s"$sends.Validator\torg.example.api.addresses")) should
        include("`rank-violation` `org.example.api.addresses->?`: (none) -> 0")
    }
  }
  "the report of a class folded into another" should {
    "show the folded class's row as folded into its target" in {
      val report = CouplingSimulation.report(graph, table, root, moves(s"$sends.Helper\tinto $sends.Service"))
      report should include(s"| `$sends.Helper` | (into `$sends.Service`) |")
    }
  }

  "the exemptions of a move" should {
    "keep a row whose pattern has a wildcard as it is, and rename a named class's" in {
      val m = moves(s"$sends.Validator\torg.example.api.addresses")
      val wildcard = Exemption("registry", s"$sends.*", "exempt", "core", "the whole package")
      val named = Exemption("class", s"$sends.Validator", "exempt", "core", "a validator")
      CouplingSimulation.exempted(Exemptions(Seq(wildcard, named)), m).rows.map(_.pattern) shouldBe
        Seq(s"$sends.*", "org.example.api.addresses.Validator")
    }
  }

  "a moves file naming a class twice" should {
    "be refused, naming the class, unless both rows move it to one place" in {
      val refused = intercept[IllegalArgumentException](
        moves(s"$sends.Validator\torg.example.api.addresses", s"$sends.Validator\torg.example.api.checks"))
      refused.getMessage shouldBe s"moves: $sends.Validator moved twice"
      moves(s"$sends.Validator\torg.example.api.addresses", s"$sends.Validator\torg.example.api.addresses").renames.size shouldBe 1
    }
  }

  "a nested class of a moved class that moves elsewhere" should {
    "take the rename of the longest class it lies under" in {
      val m = CouplingSimulation.Moves(
        Map(s"$sends.Validator" -> "org.example.api.addresses.Validator", s"$sends.Validator.Rule" -> "org.example.api.rules.Rule"),
        Set.empty,
        Nil)
      CouplingSimulation.renamed(m)(s"$sends.Validator.Rule.Inner") shouldBe "org.example.api.rules.Rule.Inner"
      CouplingSimulation.renamed(m)(s"$sends.Validator.Other") shouldBe "org.example.api.addresses.Validator.Other"
    }
  }

  "the report of a move that makes a cycle" should {
    "list the packages of the cycle, and say none for a move that changes no row" in {
      val cyclic = CouplingSimulation.report(graph, table, root, moves(s"$sends.Validator\torg.example.api.invoices"))
      cyclic should include("## Package cycles after (1)")
      cyclic should include("- 2 packages: `org.example.api.invoices`, `org.example.api.sends`")
      CouplingSimulation.report(graph, table, root, moves(s"$sends.Validator\t$sends")) should include("None.")
    }
  }
}
