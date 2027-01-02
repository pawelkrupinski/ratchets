package ratchets.quality

import java.nio.charset.StandardCharsets
import java.nio.file.{Files, Path, Paths}

import scala.jdk.CollectionConverters.*

import org.scalatest.matchers.should.Matchers
import org.scalatest.wordspec.AnyWordSpec
import ratchets.LibraryTree

/** The rule against the compiler: MutableSinkShapes is compiled with these tests, and the rule must flag exactly the
  * parameters on the lines it marks `// hit`, reading its TASTy as the real measure reads a module's.
  */
class MutableSinksTest extends AnyWordSpec with Matchers {

  private def locationOf(type_ : Class[?]): Path = Paths.get(type_.getProtectionDomain.getCodeSource.getLocation.toURI)

  private val (root, fixturePath) = LibraryTree.locate("jvm/src/test/scala/ratchets/quality/MutableSinkShapes.scala")

  private lazy val module: ListAppends.Module = {
    val directory = Files.createTempDirectory("mutable-sink-shapes")
    for (name <- Seq("MutableSinkShapes", "SinkTypes")) {
      val tasty = Option(getClass.getResourceAsStream(s"/ratchets/quality/$name.tasty"))
        .getOrElse(fail(s"no $name.tasty in the test classes"))
      try Files.copy(tasty, directory.resolve(s"$name.tasty"))
      finally tasty.close()
    }
    ListAppends.Module("quality", Seq(directory), Seq(locationOf(MutableSinkShapes.getClass), locationOf(classOf[List[?]])))
  }

  private lazy val found: ListAppends.Result = TastyRules.read(root, Seq(module)).mutableSinks

  private def sourcePath: String = found.hits.headOption.map(_.path).getOrElse(fail("no hit"))

  private def writtenAt(line: String): String = {
    val number = Files.readAllLines(root.resolve(fixturePath), StandardCharsets.UTF_8).asScala.indexWhere(_.contains(line)) + 1
    found.hits.filter(_.line == number).map(_.call).mkString
  }

  "mutable-sink" should {
    "flag exactly the marked parameters" in {
      val marked = Files
        .readAllLines(root.resolve(fixturePath), StandardCharsets.UTF_8)
        .asScala
        .zipWithIndex
        .collect { case (line, index) if line.trim.endsWith("// hit") => index + 1 }
      marked should have size 20
      found.hits.map(_.line) shouldBe marked
    }

    "name the parameter, its type and the remedy of its shape" in {
      writtenAt("def failureCallback") shouldBe
        "onFailure: Function1[Throwable, Unit]: a callback told of failures; return them beside the result"
      writtenAt("def namedCallback") shouldBe
        "read: Reading: a callback the method reports into; return what it is told beside the result"
      writtenAt("def addsToBuffer") shouldBe
        "out: ListBuffer[Int]: a collection the method only adds to; return what it adds"
      writtenAt("def memoOfTiers") shouldBe
        "byKey: Map[String, Seq[String]]: a map the method only fills; return what it found, for the caller to keep"
      writtenAt("def sortsAndReads") shouldBe "hashes: Array[Int]: an array the method changes in place; answer a new array"
    }
  }

  "its rows" should {
    "count the production sources alone, with the floor and the limit" in {
      MutableSinks.rows(found, Set(sourcePath)) shouldBe Seq(
        "scanned\tmutable-sink-tasty-files\t2",
        "limit\tmutable-sink\t0",
        s"mutable-sink\t$sourcePath\t20")
      MutableSinks.rows(found, Set("other/Elsewhere.scala")) should have size 2
      MutableSinks.explained(found, Set("other/Elsewhere.scala")) shouldBe empty
      MutableSinks.explained(found, Set(sourcePath)).head should startWith(s"mutable-sink\t$sourcePath\tfinding\t$sourcePath:")
    }
  }

  "the kind" should {
    "be off without its opt-in row, and write its floor and limit with it" in {
      val test = "class A\n"
      ReportedRows.of("mutable-sink", "", test) shouldBe empty
      ReportedRows.of("mutable-sink", "opt-in\tmutable-sink\tparameters written to are held in this repository\n", test) shouldBe
        Seq("scanned\tmutable-sink-tasty-files\t0", "limit\tmutable-sink\t0")
    }
  }
}
