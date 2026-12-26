package ratchets.bytecode

import java.nio.charset.StandardCharsets
import java.nio.file.{Files, Path}
import org.scalatest.flatspec.AnyFlatSpec
import org.scalatest.matchers.should.Matchers

/** The command lines of the bytecode measures and the guards on the module lists they read: a measure that names a
  * module whose export is missing, or is given the wrong outputs, refuses and says which.
  */
class BytecodeMeasuresSpec extends AnyFlatSpec with Matchers {

  private def exports(files: (String, String)*): Path = {
    val directory = Files.createTempDirectory("exports")
    directory.toFile.deleteOnExit()
    files.foreach { case (name, text) =>
      val file = directory.resolve(name)
      Files.write(file, text.getBytes(StandardCharsets.UTF_8))
      file.toFile.deleteOnExit()
    }
    directory
  }

  private def moduleExport(module: String): String = s"${ExportedModule.Format}\nmodule\t$module\n"

  private def refused(run: => Unit): String = intercept[RuntimeException](run).getMessage

  "the arguments" should "split `--name value` options from the positional outputs" in {
    val parsed = BytecodeMeasures.arguments(Seq("--root", "r", "out.tsv", "--exports", "e", "more.md"))
    parsed.options shouldBe Map("--root" -> "r", "--exports" -> "e")
    parsed.positional shouldBe Seq("out.tsv", "more.md")
    parsed.path("--root").toString shouldBe "r"
  }

  it should "name the option a measure needs and was not given" in {
    refused(BytecodeMeasures.arguments(Nil).required("--exports")) shouldBe "missing --exports"
  }

  "the production exports" should "be every module of the list, read from its own file" in {
    val directory = exports("coupling-modules.tsv" -> "app\tlib,util\nlib\t\n", "app.tsv" -> moduleExport("app"), "lib.tsv" -> moduleExport("lib"))
    val (units, modules) = BytecodeMeasures.productionExports(directory, "couplingReport")
    units.map(_.module) shouldBe Seq("app", "lib")
    modules shouldBe Map("app" -> Set("lib", "util"), "lib" -> Set.empty[String])
  }

  it should "refuse a module whose export names another module, and say which one is missing" in {
    val directory = exports("coupling-modules.tsv" -> "app\t\n", "app.tsv" -> moduleExport("other"))
    refused(BytecodeMeasures.productionExports(directory, "couplingReport")) shouldBe "couplingReport: no export for app"
  }

  it should "refuse an empty module list" in {
    val directory = exports("coupling-modules.tsv" -> "")
    refused(BytecodeMeasures.productionExports(directory, "effectSites")) shouldBe "effectSites: no export for "
  }

  "each measure" should "refuse the wrong number of outputs and print its usage" in {
    refused(CouplingReport.main(Array.empty)) should include("CouplingReport <rows out>")
    refused(EffectSites.main(Array("one"))) should include("EffectSites <sites out> <touches out>")
    refused(ClassCyclesReport.main(Array("one"))) should include("ClassCyclesReport <package> <markdown out>")
    refused(CouplingSimulate.main(Array("one"))) should include("CouplingSimulate <moves.tsv> <markdown out>")
    refused(ExemptionSlackReport.main(Array.empty)) should include("ExemptionSlackReport <markdown out>")
    refused(DeadCodeReport.main(Array.empty)) should include("DeadCodeReport <rows out>")
  }

  "the dead code report" should "refuse an empty module list" in {
    val directory = exports("dead-code-modules.tsv" -> "")
    refused(DeadCodeReport.main(Array("--root", directory.toString, "--exports", directory.toString, "out.tsv"))) shouldBe
      "deadCode: no analysis: dead-code-modules.tsv lists no module"
  }
}
