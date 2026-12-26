package ratchets.bytecode

import ratchets.bytecode.Coupling.{Graph, Type}
import org.scalatest.flatspec.AnyFlatSpec
import org.scalatest.matchers.should.Matchers

/** The markdown coupling report (CouplingBaseline.report) over a hand-built class graph: each section's lines, for a
  * graph with an undeclared and an unused module edge, a cycle, layer and rank violations, a package past the distance
  * limit, a split package and a declared contract.
  */
class CouplingReportSpec extends AnyFlatSpec with Matchers {

  private def t(name: String, module: String = "common", isAbstract: Boolean = false) = Type(name, module, isAbstract)

  private val pure = (1 to 8).map(i => t(s"pure.P$i"))

  private val graph = Graph(
    Seq(
      t("models.A"),
      t("models.B"),
      t("models.C"),
      t("models.D"),
      t("services.items.S"),
      t("services.items.R", isAbstract = true),
      t("services.high.H"),
      t("services.other.O"),
      t("util.Z", "worker"),
      t("tools.T", "base"),
      t("worker.W", "worker"),
      t("shared.X"),
      t("shared.Y", "worker")
    ) ++ pure,
    Set(
      "models.A" -> "services.items.S",
      "models.B" -> "services.items.S",
      "models.C" -> "services.items.S",
      "models.D" -> "services.items.S",
      "services.items.S" -> "models.A",
      "services.items.S" -> "services.high.H",
      "services.items.S" -> "services.items.R",
      "services.other.O" -> "services.items.R",
      "util.Z" -> "models.A",
      "worker.W" -> "tools.T",
      "worker.W" -> "pure.P1",
      "worker.W" -> "services.items.S"
    )
  )

  private val layers = Layers.parse(
    Seq(
      "layer\t1\tmodels\td",
      "layer\t2\tservices\ta",
      "rank\t0\tservices.items\tlow",
      "rank\t1\tservices.high\thigh"))

  private val exemptions = Exemptions.parse(
    Seq(
      "# kind\tpattern\tvalue\towner\twhy",
      "contract\tservices.items.*\titems\towner\tthe items contract",
      "member\tmodels.A\titems\towner\tfirst",
      "member\tservices.items.R\titems\towner\tsecond"
    ))

  private lazy val report = CouplingBaseline.report(
    graph,
    Map("worker" -> Set("common"), "common" -> Set("worker")),
    top = 3,
    layers = Some(layers),
    exemptions = exemptions)

  private def lines = report.linesIterator.toSeq

  "the report" should "count the classes, packages, modules and dependencies in its intro" in {
    lines(2) shouldBe "Production code (`*/src/main`): 21 top-level classes in 9 packages across 3 modules, " +
      "12 class->class dependencies (4 of them across modules)."
  }

  it should "name the module edges used but not declared and declared but not used" in {
    lines should contain("| worker | 1 | 3 | . |")
    lines should contain(
      "- `worker -> base` (1 refs) is used but not declared: it reaches `base` only through another module's dependsOn")
    lines should contain("- `common -> worker` is declared (dependsOn) but no production class uses it")
  }

  it should "sort the packages by distance, then Ce" in {
    val packageRows = lines.dropWhile(!_.startsWith("| package |")).drop(2).takeWhile(_.startsWith("| `"))
    packageRows.map(_.split('|')(1).trim) shouldBe
      Seq("`pure`", "`services.high`", "`shared`", "`tools`", "`models`", "`services.items`", "`worker`", "`services.other`", "`util`")
    packageRows should contain("| `models` | common | 4 | 0 | 2 | 1 | 1 | 0.33 | 0.00 | 0.67 |")
  }

  it should "list the cycle's edges lightest first, with at most three sample references and a trailing ellipsis" in {
    lines should contain("1. `models`, `services.items` -- 2 edges inside it, lightest first (the cheapest to cut):")
    lines should contain("   - `services.items -> models`: 1 refs (`services.items.S` -> `models.A`)")
    lines should contain(
      "   - `models -> services.items`: 4 refs (`models.A` -> `services.items.S`, `models.B` -> `services.items.S`, " +
        "`models.C` -> `services.items.S`, ...)")
  }

  it should "place each package in its layer and rank, and list the layer and rank violations" in {
    lines should contain("## Layers (8 violations)")
    lines should contain("| 2.0 | `services.items` |")
    lines should contain("| ? | `pure` `shared` `tools` `util` `worker` |")
    lines.indexOf("| 2 | `services.other` |") should be < lines.indexOf("| 2.0 | `services.items` |")
    lines.indexOf("| 1 | `models` |") should be < lines.indexOf("| 2 | `services.other` |")
    lines.indexOf("| ? | `pure` `shared` `tools` `util` `worker` |") should be > lines.indexOf("| 2.1 | `services.high` |")
    lines should contain("- `util` has no layer")
    lines.filter(_.endsWith("(`models.A` -> `services.items.S`, `models.B` -> `services.items.S`, `models.C` -> `services.items.S`, ...)")) should
      contain("- `models -> services.items` points up: 4 refs (`models.A` -> `services.items.S`, `models.B` -> `services.items.S`, `models.C` -> `services.items.S`, ...)")
    lines should contain(
      "- `services.items -> services.high` points up inside layer 2 (rank 2.0 -> 2.1; the allowed direction is " +
        "`services.high -> services.items`): 1 refs (`services.items.S` -> `services.high.H`)")
    lines should contain("- `services.other` has no rank in its layer (2)")
  }

  it should "rank the classes by fan-in, fan-out and the smaller of the two" in {
    def table(title: String) =
      lines.dropWhile(!_.startsWith(title)).dropWhile(!_.startsWith("| class")).drop(2).takeWhile(_.startsWith("| `")).map(_.split('|')(1).trim)
    table("## Top 3 classes by fan-in") shouldBe Seq("`services.items.S`", "`models.A`", "`services.items.R`")
    table("## Top 3 classes by fan-out") shouldBe Seq("`services.items.S`", "`worker.W`", "`models.A`")
    table("## God hubs") shouldBe Seq("`services.items.S`", "`models.A`", "`models.B`")
  }

  it should "count the classes past the fan-out limit, name the packages past the distance limit and the contracts" in {
    lines should contain("Classes past the fan-out limit (not exempt): 0 -- >9: 0, >14: 0, >20: 0, >30: 0")
    lines should contain("Packages of 8+ types past the distance limit (not exempt): `pure` 1.00")
    lines should contain(
      "Contract `items` (2 members, one dependency for `services.items.*`; 1 classes use it): `models.A`, `services.items.R`")
  }

  it should "count the classes past the fan-out limit by threshold, and name every package past the distance limit" in {
    val leaves = (1 to 16).map(n => t(s"leaf$n.Leaf"))
    val packA = (1 to 8).map(n => t(s"packa.A$n"))
    val packB = (1 to 8).map(n => t(s"packb.B$n"))
    val hub = Graph(
      t("hub.Hub") +: (leaves ++ packA ++ packB),
      (leaves.map(l => "hub.Hub" -> l.name) ++ Seq("hub.Hub" -> "packa.A1", "hub.Hub" -> "packb.B1")).toSet)
    val text = CouplingBaseline.report(hub, Map.empty).linesIterator.toSeq
    text should contain("Classes past the fan-out limit (not exempt): 1 -- >9: 1, >14: 1, >20: 0, >30: 0")
    val far = text.find(_.startsWith("Packages of 8+ types past the distance limit (not exempt): ")).get
    far should include("`packa` 1.00")
    far should include("`packb` 1.00")
  }

  it should "name an edge from a module with no declared dependencies as used but not declared" in {
    val twoModules = Graph(Seq(t("a.X", "app"), t("b.Y", "lib")), Set("a.X" -> "b.Y"))
    CouplingBaseline.report(twoModules, Map.empty).linesIterator.toSeq should contain(
      "- `app -> lib` (1 refs) is used but not declared: it reaches `lib` only through another module's dependsOn")
  }

  it should "name the packages split across modules" in {
    lines.dropWhile(_ != "## Split packages").drop(2) shouldBe Seq("- `shared`: common (1), worker (1)")
  }

  it should "say none for a graph with nothing to report" in {
    val empty = CouplingBaseline.report(Graph(Seq(t("a.X")), Set.empty), Map.empty).linesIterator.toSeq
    empty should contain("- none")
    empty should contain("None.")
    empty should contain("Packages of 8+ types past the distance limit (not exempt): none")
    empty.dropWhile(_ != "## Split packages").drop(2) shouldBe Seq("None.")
  }
}
