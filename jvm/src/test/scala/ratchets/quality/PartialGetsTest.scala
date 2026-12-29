package ratchets.quality

import java.nio.charset.StandardCharsets
import java.nio.file.{Files, Path, Paths}

import scala.jdk.CollectionConverters.*

import org.scalatest.matchers.should.Matchers
import org.scalatest.wordspec.AnyWordSpec
import ratchets.{LibraryTree, TestRules}

/** The rule against the compiler: PartialGetShapes is compiled with these tests, and the pass must hit exactly the
  * lines it marks `// hit`, reading its TASTy as the real measure reads a module's.
  */
class PartialGetsTest extends AnyWordSpec with Matchers {

  private def locationOf(type_ : Class[?]): Path = Paths.get(type_.getProtectionDomain.getCodeSource.getLocation.toURI)

  private val (root, fixturePath) = LibraryTree.locate("jvm/src/test/scala/ratchets/quality/PartialGetShapes.scala")

  /** The TASTy of the shapes and of the file declaring their values, in a directory of its own. */
  private lazy val reading: PartialGets.Reading = {
    val directory = Files.createTempDirectory("partial-get-shapes")
    for (name <- Seq("PartialGetShapes", "PartialGetOrigin")) {
      val tasty = Option(getClass.getResourceAsStream(s"/ratchets/quality/$name.tasty"))
        .getOrElse(fail(s"no $name.tasty in the test classes"))
      try Files.copy(tasty, directory.resolve(s"$name.tasty"))
      finally tasty.close()
    }
    val module = ListAppends.Module("quality", Seq(directory), Seq(locationOf(PartialGetShapes.getClass), locationOf(classOf[List[?]])))
    TastyRules.read(root, Seq(module)).partialGets
  }

  private def markedLines: Seq[Int] = marked("// hit")

  private def etaLines: Seq[Int] = marked("// eta")

  private def marked(marker: String): Seq[Int] =
    Files
      .readAllLines(root.resolve(fixturePath), StandardCharsets.UTF_8)
      .asScala
      .zipWithIndex
      .collect { case (line, index) if line.trim.endsWith(marker) => index + 1 }
      .toSeq

  private def sourcePath: String = reading.sources.find(fixturePath.toString.endsWith).getOrElse(fail("shapes not read"))

  private def sourceGets(lines: Seq[Int]): Map[String, Seq[Safety.Finding]] =
    Map(sourcePath -> lines.map(Safety.Finding(_, ".get")))

  "the pass" should {
    "hit exactly the get of an Option, Some, Try, Either projection and Optional, declared here or in another file" in {
      markedLines.size should be > 8
      reading.hits.map(_._2).toSeq.sorted shouldBe markedLines
    }

    "read both sources" in {
      reading.sources should have size 2
    }
  }

  "the filter" should {
    "drop an eta-expanded get passed to a constructor or a method, keep every real one" in {
      etaLines should have size 2
      val kept = reading.filter(sourceGets((markedLines ++ etaLines).sorted))(sourcePath).map(_.line)
      kept shouldBe markedLines
    }

    "remove from the source reader's rows exactly the eta-expanded gets of the shapes" in {
      val source = Files.readString(root.resolve(fixturePath), StandardCharsets.UTF_8)
      val rows = MethodMeasures
        .parse(sourcePath, source)
        .fold(fail(_), tree => PartialCalls.of(tree, PartialCalls.declaredNames(Seq(tree)), TestRules.Everything))
        .filter(_.what == ".get")
      val before = rows.map(_.line)
      val after = reading.filter(Map(sourcePath -> rows))(sourcePath).map(_.line)
      (before.toSet -- after.toSet).toSeq.sorted shouldBe etaLines
      after.distinct shouldBe markedLines.filter(before.contains) // a chain of two gets is two rows on one line
    }

    "keep the other findings of a source" in {
      val head = Map(sourcePath -> Seq(Safety.Finding(1000, ".head")))
      reading.filter(head)(sourcePath).map(_.what) shouldBe Seq(".head")
    }

    "keep every row of a source it has no TASTy for, and of every source when it read none" in {
      val rows = Map("other/Elsewhere.scala" -> Seq(Safety.Finding(7, ".get")))
      reading.filter(rows)("other/Elsewhere.scala").map(_.line) shouldBe Seq(7)
      PartialGets.Empty.filter(rows)("other/Elsewhere.scala").map(_.line) shouldBe Seq(7)
    }
  }
}
