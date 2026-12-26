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

  private def lines(source: String): Seq[String] = ApiSurface.of("Example.scala", source).fold(why => fail(why), identity)

  "the surface lines" should {
    "name each object, trait, class and its members, a default shown as `= _`" in {
      lines(
        "package p\nobject A {\n  val Limit: Int = 3\n  var count: Long = 0L\n  def run[T](a: T, b: Int = 1)(using c: String): Unit = ()\n  type Id = String\n}\n" +
          "trait Port { def read(path: String): String; val name: String; var n: Int; type Out }\n" +
          "case class Pair(val left: Int, right: String = \"x\")\nclass Plain(a: Int)"
      ) shouldBe Seq(
        "jvm p.A object",
        "jvm p.A.Limit: Int",
        "jvm p.A.count: Long",
        "jvm p.A.run[T](a: T, b: Int = _)(using c: String): Unit",
        "jvm p.A.Id type = String",
        "jvm p.Port trait",
        "jvm p.Port.read(path: String): String",
        "jvm p.Port.name: String",
        "jvm p.Port.n: Int",
        "jvm p.Port.Out type",
        "jvm p.Pair case class",
        "jvm p.Pair.<init>(val left: Int, right: String = _)",
        "jvm p.Plain class",
        "jvm p.Plain.<init>(a: Int)"
      )
    }

    "name an enum, its cases, a given and an extension's members, and show parents and type parameters" in {
      lines(
        "package p\nenum Color { case Red, Green; case Blue(shade: Int) }\n" +
          "object B extends Base with Other {\n  given ordering: Ordering[Int] = Ordering.Int\n  given named: Show[Int] with { def show: String = \"\" }\n" +
          "  extension (n: Int) { def double: Int = n * 2 }\n}\ntrait Box[A, B] extends Base"
      ) shouldBe Seq(
        "jvm p.Color enum",
        "jvm p.Color.<init>",
        "jvm p.Color.Red case",
        "jvm p.Color.Green case",
        "jvm p.Color.Blue case",
        "jvm p.Color.Blue.<init>(shade: Int)",
        "jvm p.B object extends Base with Other",
        "jvm p.B.ordering given: Ordering[Int]",
        "jvm p.B.named given: Show[Int]",
        "jvm p.B.double: Int",
        "jvm p.Box[A, B] trait extends Base"
      )
    }

    "name the member of an extension written without braces" in {
      lines("package p\nobject B {\n  extension (n: Int) def triple: Int = n * 3\n}") shouldBe
        Seq("jvm p.B object", "jvm p.B.triple: Int")
    }

    "leave out a private member and everything inside it" in {
      lines("package p\nobject A {\n  private val hidden: Int = 1\n  private[p] object Inner { val x: Int = 1 }\n  def shown: Int = 2\n}") shouldBe Seq(
        "jvm p.A object",
        "jvm p.A.shown: Int"
      )
    }

    "say why a source does not parse" in {
      ApiSurface.of("Broken.scala", "object {").isLeft shouldBe true
    }
  }

  "the surface file" should {
    "start with the fingerprint of the sources and list the sorted distinct lines" in {
      val root = Files.createTempDirectory("surface")
      val out = root.resolve("api.txt")
      try {
        Files.write(root.resolve("A.scala"), "package p\nobject A { def b: Int = 1; def a: Int = 2 }".getBytes(StandardCharsets.UTF_8))
        ApiSurface.main(Array("--root", root.toString, "--out", out.toString))
        val written = Files.readAllLines(out).asScala.toSeq
        written.head should fullyMatch regex "# sources [0-9a-f]{64}"
        written.tail shouldBe Seq("jvm p.A object", "jvm p.A.a: Int", "jvm p.A.b: Int")
      } finally {
        Files.deleteIfExists(out)
        Files.deleteIfExists(root.resolve("A.scala"))
        Files.deleteIfExists(root)
      }
    }
  }

  "the surface tool" should {
    "refuse a missing flag with its usage, and a source that does not parse naming it" in {
      val usage = "ApiSurface --root <directory of scala sources> --out <file>"
      intercept[RuntimeException](ApiSurface.main(Array.empty[String])).getMessage shouldBe usage
      intercept[RuntimeException](ApiSurface.main(Array("--root", "somewhere"))).getMessage shouldBe usage
      val root = Files.createTempDirectory("surface-broken")
      try {
        Files.write(root.resolve("Broken.scala"), "object {".getBytes(StandardCharsets.UTF_8))
        val refused = intercept[RuntimeException](ApiSurface.main(Array("--root", root.toString, "--out", root.resolve("api.txt").toString)))
        refused.getMessage should include("Broken.scala")
      } finally {
        Files.deleteIfExists(root.resolve("Broken.scala"))
        Files.deleteIfExists(root)
      }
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
