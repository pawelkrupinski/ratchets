package ratchets.quality

import ratchets.TestRules
import ratchets.quality.FamilyTypes.{Resolver, Source, TypeDef}
import org.scalatest.matchers.should.Matchers
import org.scalatest.wordspec.AnyWordSpec
import scala.meta.*
import scala.meta.transversers.XtensionCollectionLikeUI

/** What a family's types are read as: the assertions a `thePoint` block holds, and where a written name resolves
  * among several types of one simple name (the type's scope, then its imports).
  */
class FamilyTypesTest extends AnyWordSpec with Matchers {

  private def pointBlocks(statements: String): Seq[Seq[Int]] = {
    val tree = MethodMeasures.parse("Spec.scala", s"object O {\n  def f() = {\n$statements\n  }\n}").fold(fail(_), identity)
    FamilyTypes.pointBlocks(tree.collect { case d: Defn.Def => d.body }.head)
  }

  private def typesOf(sources: Source*): Seq[TypeDef] =
    sources.flatMap(s => FamilyTypes.read(s, TestRules.knowledge.sql).fold(fail(_), identity))

  "the assertions of a point block" should {
    "be a matcher, an assertion call, one applied further or one selected from, and nothing else" in {
      pointBlocks("    thePoint { x shouldBe 1 }") shouldBe Seq(Seq(3))
      pointBlocks("    thePoint(x shouldBe 1)") shouldBe Seq(Seq(3))
      pointBlocks("    thePoint { assert(x == 1) }") shouldBe Seq(Seq(3))
      pointBlocks("    thePoint { intercept[Boom](run()).getMessage }") shouldBe Seq(Seq(3))
      pointBlocks("    thePoint { fixture.assertResult(1)(x) }") shouldBe Seq(Seq(3))
      pointBlocks("    thePoint { assertThrows[Boom] }") shouldBe Seq(Seq(3))
      pointBlocks("    thePoint { setup() }") shouldBe Nil
      pointBlocks("    thePoint {\n      setup()\n      x shouldBe 1\n    }") shouldBe Seq(Seq(5))
    }
  }

  "a written name among types of one simple name" should {
    val types = typesOf(
      Source("m/a/Foo.scala", "package a\n\nclass Foo\n", production = true),
      Source("m/b/Foo.scala", "package b\n\nclass Foo\n", production = true),
      Source("m/c/User.scala", "package c\n\nimport a.Foo\n\nclass ByName\n", production = true),
      Source("m/d/User.scala", "package d\n\nimport b.*\n\nclass ByWildcard\n", production = true),
      Source("m/e/User.scala", "package e\n\nclass Alone\n", production = true),
      Source("m/b/Own.scala", "package b\n\nclass Neighbour\n", production = true)
    )
    val resolver = new Resolver(types)
    def of(name: String): TypeDef = types.find(_.name == name).get

    "be the one an import names, by name or by wildcard" in {
      resolver.resolve("Foo", of("ByName")).map(_.id) shouldBe Some("a.Foo")
      resolver.resolve("Foo", of("ByWildcard")).map(_.id) shouldBe Some("b.Foo")
    }

    "be the one in the type's own scope, and none when nothing settles it" in {
      resolver.resolve("Foo", of("Neighbour")).map(_.id) shouldBe Some("b.Foo")
      resolver.resolve("Foo", of("Alone")) shouldBe None
      resolver.resolve("Missing", of("Alone")) shouldBe None
    }

    "be the one a qualified name says" in {
      resolver.resolve("a.Foo", of("Alone")).map(_.id) shouldBe Some("a.Foo")
    }
  }

  "a type read from a source" should {
    "name what it declares, abstract or not, a pattern's names joined, and the types it wraps with the arguments dropped" in {
      val types = typesOf(
        Source(
          "m/a/Port.scala",
          """package a
            |
            |trait Port {
            |  def run(n: Int): Int
            |  val limit: Int
            |  val sender: Sender[String]
            |  def tagged: Sender[Int] @unchecked
            |}
            |
            |class Impl(sender: Sender[String], lazily: => Clock, annotated: Wallet @unchecked) extends Port {
            |  val limit = 1
            |  val (left, right) = (1, 2)
            |  def run(n: Int): Int = n
            |}
            |""".stripMargin,
          production = true))
      val port = types.find(_.name == "Port").get
      port.declared shouldBe Set("run", "limit", "sender", "tagged")
      port.abstractMembers shouldBe 4
      port.wrapped shouldBe Seq("Int", "Int", "Sender", "Sender")
      val impl = types.find(_.name == "Impl").get
      impl.declared shouldBe Set("limit", "(left, right)", "run")
      impl.wrapped shouldBe Seq("Sender", "Clock", "Wallet")
    }
  }
}
