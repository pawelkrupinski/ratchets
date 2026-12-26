package ratchets.bytecode

import org.scalatest.matchers.should.Matchers
import org.scalatest.wordspec.AnyWordSpec

import java.nio.charset.StandardCharsets
import java.nio.file.{Files, Path}

/** The export of one module's compile analysis (ExportedModule.read): the rows it holds, grouped, and the files it refuses. */
class ExportedModuleSpec extends AnyWordSpec with Matchers {

  private def exported(lines: String*): Path = {
    val file = Files.createTempFile("export", ".tsv")
    file.toFile.deleteOnExit()
    Files.write(file, lines.mkString("\n").getBytes(StandardCharsets.UTF_8))
    file
  }

  private def refusal(lines: String*): String =
    intercept[IllegalStateException](ExportedModule.read(exported(lines*))).getMessage

  "a module's export" should {
    "be read row by row, its classes and products grouped by source" in {
      val module = ExportedModule.read(
        exported(
          ExportedModule.Format,
          "module\tapi",
          "class-directory\ttarget/classes",
          "class\ta/A.scala\ta.A",
          "class\ta/A.scala\ta.A.Inner",
          "class\ta/B.scala\ta.B",
          "product\ta/A.scala\ttarget/classes/a/A.class",
          "binary\ta.A\ta.A$",
          "internal\ta.A\ta.B",
          "external\ta.A\tother.C$",
          "abstract\ta.B",
          "uses\ta.A\trun"))
      module.module shouldBe "api"
      module.classDirectories shouldBe Seq("target/classes")
      module.classesBySource shouldBe Seq("a/A.scala" -> Seq("a.A", "a.A.Inner"), "a/B.scala" -> Seq("a.B"))
      module.productsBySource shouldBe Map("a/A.scala" -> Seq("target/classes/a/A.class"))
      module.binariesOf shouldBe Map("a.A" -> Seq("a.A$"))
      module.internalDependencies shouldBe Seq("a.A" -> "a.B")
      module.externalDependencies shouldBe Seq("a.A" -> "other.C$")
      module.abstractClasses shouldBe Set("a.B")
      module.usedNames shouldBe Seq("a.A" -> "run")
    }

    "be refused when it is of another format, empty, malformed or holds no single module" in {
      refusal("ratchets-export\t0", "module\tapi") should include("not a ratchets-export\t1 file (first line ratchets-export\t0)")
      refusal() should include("(first line ")
      refusal(ExportedModule.Format, "module\tapi", "class\tonly-two") should include("malformed row class\tonly-two")
      refusal(ExportedModule.Format, "module\tapi", "nonsense\ta\tb") should include("malformed row nonsense\ta\tb")
      refusal(ExportedModule.Format, "class\ta/A.scala\ta.A") should endWith("expected one module row, got 0")
      refusal(ExportedModule.Format, "module\tone", "module\ttwo") should endWith("expected one module row, got 2")
    }
  }
}
