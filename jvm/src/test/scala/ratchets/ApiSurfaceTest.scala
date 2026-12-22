package ratchets

import java.nio.charset.StandardCharsets
import java.nio.file.Files
import org.scalatest.matchers.should.Matchers
import org.scalatest.wordspec.AnyWordSpec
import scala.jdk.CollectionConverters.*

class ApiSurfaceTest extends AnyWordSpec with Matchers {

  private def inferred(source: String): Seq[String] = ApiSurface.inferred("Example.scala", source).fold(why => fail(why), identity)

  "the surface" should {
    "name a public member whose type is inferred, by file and line" in {
      inferred("package p\nobject A {\n  val Limit = 3\n  def name = \"a\"\n}") shouldBe Seq(
        "Example.scala:3 jvm p.A.Limit: _",
        "Example.scala:4 jvm p.A.name: _"
      )
    }

    "leave a typed member, a private one and one inside a private type alone" in {
      inferred("package p\nobject A {\n  val Limit: Int = 3\n  private val Hidden = 1\n  private[p] def h = 2\n  private object B { val X = 1 }\n}") shouldBe empty
    }
  }

  "the library's own public Scala" should {
    "give every public val and def an explicit type (an inferred one is not compared by the API guard)" in {
      val root = LibraryTree.file("jvm/src/main/scala")
      val sources = Files.walk(root).iterator().asScala.filter(_.toString.endsWith(".scala")).toSeq.sortBy(_.toString)
      sources.size should be > 20
      val untyped = sources.flatMap { path =>
        val text = new String(Files.readAllBytes(path), StandardCharsets.UTF_8)
        ApiSurface.inferred(root.getParent.getParent.getParent.relativize(path).toString, text).fold(why => fail(why), identity)
      }
      withClue(s"public members without an explicit type (annotate them):\n${untyped.mkString("\n")}\n") { untyped shouldBe empty }
    }
  }
}
