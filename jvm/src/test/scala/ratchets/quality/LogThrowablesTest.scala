package ratchets.quality

import java.nio.charset.StandardCharsets
import java.nio.file.{Files, Path, Paths}

import scala.jdk.CollectionConverters.*

import org.scalatest.matchers.should.Matchers
import com.typesafe.scalalogging.Logger
import ratchets.LibraryTree
import org.scalatest.wordspec.AnyWordSpec

/** The rule against the compiler: LogThrowableShapes is compiled with these tests, and the rule must flag exactly the
  * lines it marks `// hit`, reading its TASTy as the real measure reads a module's.
  */
class LogThrowablesTest extends AnyWordSpec with Matchers {

  private def locationOf(type_ : Class[?]): Path = Paths.get(type_.getProtectionDomain.getCodeSource.getLocation.toURI)

  private val (root, fixturePath) = LibraryTree.locate("jvm/src/test/scala/ratchets/quality/LogThrowableShapes.scala")

  /** Every class the fixture compiles to, TASTy alone, in a directory of its own, typed against the test classes. */
  private def fixtureDirectory(): Path = {
    val directory = Files.createTempDirectory("log-throwable-shapes")
    val tasty = Option(getClass.getResourceAsStream("/ratchets/quality/LogThrowableShapes.tasty"))
      .getOrElse(fail("no LogThrowableShapes.tasty in the test classes"))
    try Files.copy(tasty, directory.resolve("LogThrowableShapes.tasty"))
    finally tasty.close()
    directory
  }

  private lazy val result: ListAppends.Result = {
    val classpath = Seq(locationOf(LogThrowableShapes.getClass), locationOf(classOf[List[?]]), locationOf(classOf[Logger]))
    val module = ListAppends.Module("quality", Seq(fixtureDirectory()), classpath)
    TastyRules.read(root, Seq(module), Seq(LogThrowables.Rule)).head
  }

  private def markedLines: Seq[Int] =
    Files
      .readAllLines(root.resolve(fixturePath), StandardCharsets.UTF_8)
      .asScala
      .zipWithIndex
      .collect { case (line, index) if line.trim.endsWith("// hit") => index + 1 }
      .toSeq

  "the rule" should {
    "read the fixture's TASTy" in {
      result.tastyFiles shouldBe 1
    }

    "flag exactly the logger calls whose message interpolates a Throwable" in {
      markedLines.size should be > 10
      result.hits.map(_.line) shouldBe markedLines
    }

    "name the level" in {
      result.hits.map(_.call).distinct should contain allOf ("error", "warn", "info", "debug", "trace")
    }

    "write a row per source and the floor's count" in {
      val path = result.hits.map(_.path).distinct.head
      fixturePath.toString should endWith(path)
      LogThrowables.rows(result) shouldBe Seq(
        "scanned\tlog-interpolated-throwable-tasty-files\t1",
        "limit\tlog-interpolated-throwable\t0",
        s"log-interpolated-throwable\t$path\t${markedLines.size}"
      )
    }

    "explain each hit with its position and the remedy" in {
      val hit = result.hits.head
      LogThrowables.explained(result).head should startWith(
        s"log-interpolated-throwable\t${hit.path}\tfinding\t${hit.path}:${hit.line}\t${hit.call}: ")
    }
  }
}
