package ratchets.quality

import java.nio.charset.StandardCharsets
import java.nio.file.{Files, Path, Paths}

import scala.jdk.CollectionConverters.*

import org.scalatest.matchers.should.Matchers
import ratchets.LibraryTree
import org.scalatest.wordspec.AnyWordSpec

/** The rule against the compiler: ListAppendShapes is compiled with these tests, and the rule must flag exactly the
  * lines it marks `// append`, reading its TASTy as the real measure reads a module's.
  */
class ListAppendsTest extends AnyWordSpec with Matchers {

  private def locationOf(type_ : Class[?]): Path = Paths.get(type_.getProtectionDomain.getCodeSource.getLocation.toURI)

  /** The directory the fixture's path is read from, and the fixture's path from it (what its hits name). */
  private val (root, fixturePath) = LibraryTree.locate("jvm/src/test/scala/ratchets/quality/ListAppendShapes.scala")

  /** The fixture's TASTy alone, in a directory of its own, typed against the test classes and the Scala library. */
  private lazy val result: ListAppends.Result = {
    val testClasses = locationOf(ListAppendShapes.getClass) // the test classes, a directory or a jar
    val tasty = Option(getClass.getResourceAsStream("/ratchets/quality/ListAppendShapes.tasty"))
      .getOrElse(fail(s"no ListAppendShapes.tasty in $testClasses"))
    val directory = Files.createTempDirectory("list-append-shapes")
    try Files.copy(tasty, directory.resolve("ListAppendShapes.tasty"))
    finally tasty.close()
    val module = ListAppends.Module("quality", Seq(directory), Seq(testClasses, locationOf(classOf[List[?]])))
    ListAppends.of(root, Seq(module), excluded = Set.empty)
  }

  private def recordedPaths: Seq[String] = result.hits.map(_.path).distinct

  private def markedLines: Seq[Int] =
    Files
      .readAllLines(root.resolve(fixturePath), StandardCharsets.UTF_8)
      .asScala
      .zipWithIndex
      .collect { case (line, index) if line.trim.endsWith("// append") => index + 1 }
      .toSeq

  "the rule" should {
    "read the fixture's TASTy" in {
      result.tastyFiles shouldBe 1
    }

    "flag exactly the appends to a List, and no append to a Vector or Seq, concatenation or prepend" in {
      markedLines.size should be > 10
      result.hits.map(_.line) shouldBe markedLines
      // the path the compiler recorded is relative to the build that compiled it (this library's jvm/ or a consumer's root)
      recordedPaths should have size 1
      fixturePath.toString should endWith(recordedPaths.head)
    }

    "name the call" in {
      result.hits.map(_.call) should contain allOf (":+", "appended", "++ of one element", "concat of one element")
    }

    "write a row per source and the floor's count" in {
      ListAppends.rows(result) shouldBe Seq(
        "scanned\tlist-append-tasty-files\t1",
        "limit\tlist-append\t0",
        s"list-append\t${recordedPaths.head}\t${markedLines.size}"
      )
    }
  }

  "a source path" should {
    "be made relative to the root when the compiler recorded it absolute" in {
      ListAppends.relative(Paths.get("/work/repo"), "/work/repo/src/A.scala") shouldBe "src/A.scala"
    }

    "stay as recorded when it is relative" in {
      ListAppends.relative(Paths.get("/work/repo"), "src/A.scala") shouldBe "src/A.scala"
    }
  }

  "the module inputs" should {
    "parse `<module><TAB><class dirs><TAB><classpath>`" in {
      ListAppends.parseModules(Seq("api\t/a/classes:/a/test-classes\t/x.jar:/y.jar", "")) shouldBe Seq(
        ListAppends.Module(
          "api",
          Seq(Paths.get("/a/classes"), Paths.get("/a/test-classes")),
          Seq(Paths.get("/x.jar"), Paths.get("/y.jar"))))
    }

    "refuse a line of another shape" in {
      an[IllegalArgumentException] should be thrownBy ListAppends.parseModules(Seq("api\t/a/classes"))
    }
  }

  "a module with no TASTy file" should {
    "be read as no file and no hit" in {
      val empty = ListAppends.Module("empty", Seq(Files.createTempDirectory("list-append-empty")), Nil)
      val read = ListAppends.of(root, Seq(empty), excluded = Set.empty)
      (read.tastyFiles, read.hits) shouldBe ((0, Nil))
    }
  }

  "a module whose TASTy the inspector cannot read" should {
    "fail naming the module, with the inspector's own error as the cause" in {
      val tasty = getClass.getResourceAsStream("/ratchets/quality/ListAppendShapes.tasty").readAllBytes()
      val newerCompiler = tasty.clone()
      newerCompiler(4) = 0xff.toByte // the major version: a file written by a compiler this one cannot read
      val directory = Files.createTempDirectory("list-append-newer")
      Files.write(directory.resolve("ListAppendShapes.tasty"), newerCompiler)
      val module = ListAppends.Module("newer", Seq(directory), Seq(locationOf(classOf[List[?]])))
      val failure = intercept[IllegalStateException](ListAppends.of(root, Seq(module), excluded = Set.empty))
      failure.getMessage should include("the TASTy of module newer could not be read")
      failure.getCause.getMessage should include("Forward incompatible TASTy file")
    }
  }
}
