package ratchets.bytecode

import java.nio.charset.StandardCharsets
import java.nio.file.{Files, Path, Paths}
import org.scalatest.flatspec.AnyFlatSpec
import org.scalatest.matchers.should.Matchers
import ratchets.LibraryTree
import scala.jdk.CollectionConverters.*

/** The report mains of the bytecode measures (CouplingReport, EffectSites, ClassCyclesReport, ExemptionSlackReport), run over a
  * project written to a temporary folder from the class files and sources of the specs' own fixtures, as the build's export
  * would describe it: what each writes, what it prints and the exit code a refused exemption table ends with.
  */
class MeasureMainsSpec extends AnyFlatSpec with Matchers {

  private val Slack = "ratchets.bytecode.couplingfixture.slack"
  private val Repo = "ratchets.bytecode.effectfixture.repo"
  private val Construction = "ratchets.bytecode.constructionfixture"
  private val Controllers = "ratchets.bytecode.couplingfixture.controllers"

  private def text(path: Path): String = new String(Files.readAllBytes(path), StandardCharsets.UTF_8)

  private def put(path: Path, lines: String*): Path = {
    Files.createDirectories(path.getParent)
    Files.write(path, lines.map(_ + "\n").mkString.getBytes(StandardCharsets.UTF_8))
    path
  }

  /** The library's test sources, in the library's checkout or in a consumer's `vendor/ratchets` (`LibraryTree`). */
  private val testSources: Path = LibraryTree.file("jvm/src/test/scala")

  /** A project of one module `app` made of the fixture packages: its sources copied to `app/src/main/scala`, their class files
    * (read from the test classes, a jar under sbt 2) copied beside, and `<exports>/app.tsv` describing them.
    */
  private final case class Project(root: Path, exports: Path)

  private def project(packages: String*): Project = {
    val root = Files.createTempDirectory("measure-mains")
    val exports = root.resolve("exports")
    val rows = packages.flatMap { pkg =>
      val sourceDirectory = testSources.resolve(pkg.replace('.', '/'))
      val sources = Files.list(sourceDirectory).iterator.asScala.filter(_.toString.endsWith(".scala")).toSeq.sortBy(_.toString)
      val copied = sources.map { s =>
        val relative = s"app/src/main/scala/${pkg.replace('.', '/')}/${s.getFileName}"
        put(root.resolve(relative), text(s).stripSuffix("\n"))
        relative -> text(s)
      }
      CouplingFixtures.compiledFiles(pkg).flatMap { case (file, bytes) =>
        val binary = pkg + "." + file.stripSuffix(".class")
        val top = file.stripSuffix(".class").takeWhile(_ != '$')
        val owner = copied.find { case (_, source) => source.matches(s"(?s).*\\b(class|object|trait)\\s+$top\\b.*") }
        owner.toSeq.flatMap { case (relative, _) =>
          val classFile = root.resolve("classes").resolve(pkg.replace('.', '/')).resolve(file)
          Files.createDirectories(classFile.getParent)
          Files.write(classFile, bytes)
          val sourceName = binary.replace('$', '.').stripSuffix(".")
          Seq(s"class\t$relative\t$sourceName", s"product\t$relative\t$classFile", s"binary\t$sourceName\t$binary")
        }
      }
    }
    put(
      exports.resolve("app.tsv"),
      (ExportedModule.Format +: "module\tapp" +: rows.distinct)*)
    put(exports.resolve("coupling-modules.tsv"), "app\t")
    Project(root, exports)
  }

  private def common(p: Project): Seq[String] = Seq("--root", p.root.toString, "--exports", p.exports.toString)

  private def couplingArguments(p: Project, exemptions: Seq[String]): Seq[String] =
    common(p) ++ Seq(
      "--layers", put(p.root.resolve("layers.tsv")).toString,
      "--exemptions", put(p.root.resolve("exemptions.tsv"), exemptions*).toString)

  /** The arguments of EffectSites over `p`: its rules name no adapter that holds a class, so every effect counts; `outputs` the files written. */
  private def effectArguments(p: Project, outputs: Seq[Path]): Array[String] = {
    val rules = put(p.root.resolve("effect-rules.tsv"), "adapter\tnothing.here.*\tno class here is an adapter, so every effect counts")
    (common(p) ++ Seq("--effect-rules", rules.toString) ++ outputs.map(_.toString)).toArray
  }

  "the coupling report" should "write every output beside the rows and exit 0 when no exemption is refused" in {
    val p = project(Slack)
    val out = p.root.resolve("out")
    val args = couplingArguments(p, Nil) ++ Seq("--exempted", out.resolve("exempted.tsv").toString) ++
      Seq("rows.tsv", "report.md", "edges.tsv", "fanouts.tsv", "collaborators.tsv", "shapes.tsv").map(out.resolve(_).toString)
    CouplingReport.run(args.toArray) shouldBe 0
    Seq("rows.tsv", "report.md", "edges.tsv", "fanouts.tsv", "collaborators.tsv", "shapes.tsv", "exempted.tsv", "limits.tsv").foreach { name =>
      withClue(name)(Files.isRegularFile(out.resolve(name)) shouldBe true)
    }
    text(out.resolve("rows.tsv")) should startWith(CouplingBaseline.BaselineHeader.head)
    text(out.resolve("edges.tsv")) should include(s"$Slack.Asker")
  }

  it should "end with the refusal's exit code when an exemption row exempts nothing" in {
    val p = project(Slack)
    val rows = p.root.resolve("rows.tsv")
    val stale = s"class\t$Slack.Forwarder\t99\towner\tnothing needs it"
    CouplingReport.run((couplingArguments(p, Seq("# kind\tpattern\tvalue\towner\twhy", stale)) :+ rows.toString).toArray) shouldBe 1
    Files.isRegularFile(rows) shouldBe true
  }

  it should "end its process with that exit code (main exits only for a refusal, so an in-process sbt run is never cut short)" in {
    val p = project(Slack)
    val rows = p.root.resolve("rows.tsv")
    val stale = s"class\t$Slack.Forwarder\t99\towner\tnothing needs it"
    def location(c: Class[?]) = Paths.get(c.getProtectionDomain.getCodeSource.getLocation.toURI).toString
    val classPath = Seq(CouplingReport.getClass, classOf[scala.Predef.type], classOf[scala.runtime.Scala3RunTime.type])
      .map(location)
      .distinct
      .mkString(java.io.File.pathSeparator)
    val javaBinary = Paths.get(System.getProperty("java.home"), "bin", "java").toString
    val command = Seq(javaBinary, "-cp", classPath, "ratchets.bytecode.CouplingReport") ++
      couplingArguments(p, Seq("# kind\tpattern\tvalue\towner\twhy", stale)) :+ rows.toString
    val process =
      new ProcessBuilder(command*).redirectErrorStream(true).redirectOutput(p.root.resolve("child.log").toFile).start()
    process.waitFor() shouldBe 1
    withClue(text(p.root.resolve("child.log"))) { Files.isRegularFile(rows) shouldBe true }
  }

  "the effect sites" should "write the sites, the touches and the construction sites of the production classes" in {
    val p = project(Repo)
    val out = p.root.resolve("out")
    EffectSites.main(effectArguments(p, Seq("sites.tsv", "touches.tsv", "construction.tsv").map(out.resolve)))
    text(out.resolve("sites.tsv")) should not be empty
    Files.isRegularFile(out.resolve("construction.tsv")) shouldBe true
  }

  it should "write every construction site of the classes built with an effect" in {
    val p = project(Construction)
    val out = p.root.resolve("out")
    EffectSites.main(effectArguments(p, Seq("sites.tsv", "touches.tsv", "construction.tsv").map(out.resolve)))
    text(out.resolve("construction.tsv")) should include("ClockAtBirth")
  }

  it should "refuse a project in which no class performs an effect" in {
    val p = project(Slack)
    val arguments = effectArguments(p, Seq(p.root.resolve("s.tsv"), p.root.resolve("t.tsv")))
    intercept[IllegalStateException](EffectSites.main(arguments)).getMessage should include("effectSites: no effect site in")
  }

  "the class cycles report" should "read an order given inline or as a table of classes" in {
    val p = project(Slack)
    val inline = p.root.resolve("inline.md")
    val table = p.root.resolve("table.md")
    val order = put(p.root.resolve("order.tsv"), "Asker\t0", "Forwarder\t1")
    val base = couplingArguments(p, Nil)
    ClassCyclesReport.main((base ++ Seq(Slack, inline.toString, "Asker<Forwarder")).toArray)
    ClassCyclesReport.main((base ++ Seq(Slack, table.toString, order.toString)).toArray)
    text(inline) should not be empty
    text(table) should not be empty
  }

  "the exemption slack report of a repository with controllers" should "require the seams of the route interpreters and read their class files" in {
    val p = project(Controllers)
    val rules = put(
      p.root.resolve("measure-rules.tsv"),
      s"controller-type\t$Controllers.Controller\tthe type every controller extends, as the table says",
      s"route-interpreter\t$Controllers.Routes\tthe interpreter every secured route is built through",
      s"no-auth-route-interpreter\t$Controllers.OpenRoutes\tthe interpreter every open route is built through")
    val baseline = put(p.root.resolve("baseline.tsv"), s"fanout\t$Controllers.Orders\t9", s"fanout\t$Controllers.Idle\t9")
    val out = p.root.resolve("slack.md")
    val capture = p.root.resolve("capture")
    val args = couplingArguments(p, Nil) ++ Seq("--measure-rules", rules.toString, "--baseline", baseline.toString, out.toString, capture.toString)
    ExemptionSlackReport.main(args.toArray)
    text(out) should include("Required controller seams (never cut)")
    text(out) should include(s"`$Controllers.Routes`: held by 1 of 1 controllers")
    text(out) should include(s"`$Controllers.Contracts`")
    text(out) should include("endpoint contract: hands out `Stream`, which the route methods take")
    Files.isRegularFile(capture.resolve("EndpointInterpreter.tsv")) shouldBe true
    Files.isRegularFile(capture.resolve(s"$Controllers.Idle.tsv")) shouldBe true
  }

  it should "judge a controller beside a type of the sources whose class file was not read" in {
    val p = project(Controllers)
    val table = p.exports.resolve("app.tsv")
    Files.write(table, Files.readAllLines(table).asScala.filterNot(l => (l.startsWith("product\t") || l.startsWith("binary\t")) && l.contains("Idle")).mkString("", "\n", "\n").getBytes(StandardCharsets.UTF_8))
    val rules = put(
      p.root.resolve("measure-rules.tsv"),
      s"controller-type\t$Controllers.Controller\tthe type every controller extends, as the table says",
      s"route-interpreter\t$Controllers.Routes\tthe interpreter every secured route is built through",
      s"no-auth-route-interpreter\t$Controllers.OpenRoutes\tthe interpreter every open route is built through")
    val baseline = put(p.root.resolve("baseline.tsv"), s"fanout\t$Controllers.Orders\t9")
    val out = p.root.resolve("slack.md")
    ExemptionSlackReport.main((couplingArguments(p, Nil) ++ Seq("--measure-rules", rules.toString, "--baseline", baseline.toString, out.toString)).toArray)
    text(out) should include(s"`$Controllers.Routes`: held by 1 of 1 controllers")
  }

  "the exemption slack report" should "read the classes of every subject and write the capture of each" in {
    val p = project(Slack)
    val baseline = put(p.root.resolve("baseline.tsv"), s"fanout\t$Slack.Asker\t9")
    val out = p.root.resolve("slack.md")
    val capture = p.root.resolve("capture")
    ExemptionSlackReport.main((couplingArguments(p, Nil) ++ Seq("--baseline", baseline.toString, out.toString, capture.toString)).toArray)
    text(out) should include("Asker")
    Files.isRegularFile(capture.resolve(s"$Slack.Asker.tsv")) shouldBe true
  }

  it should "name a declared contract as the reason its members are one dependency" in {
    val p = project(Slack)
    val baseline = put(p.root.resolve("baseline.tsv"), s"fanout\t$Slack.Asker\t9")
    val out = p.root.resolve("slack.md")
    val contract = Seq(
      "# kind\tpattern\tvalue\towner\twhy",
      s"contract\t$Slack.Asker\tstorage\towner\tthe asker's storage",
      s"member\t$Slack.Store\tstorage\towner\tstorage",
      s"member\t$Slack.Hashing\tstorage\towner\tstorage")
    ExemptionSlackReport.main((couplingArguments(p, contract) ++ Seq("--baseline", baseline.toString, out.toString)).toArray)
    text(out) should include("a declared contract")
  }

  "the coupling graph of a project" should "hold its classes, with no infrastructure package unless it is given one" in {
    val p = project(Slack)
    val (units, _) = BytecodeMeasures.productionExports(p.exports, "couplingReport")
    val (graph, _) = CouplingAnalysis.graph(p.root, units, ratchets.config.MeasureRules.Empty)
    graph.types.map(_.name) should contain(s"$Slack.Asker")
  }
}
