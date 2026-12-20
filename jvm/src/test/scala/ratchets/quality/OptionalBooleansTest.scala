package ratchets.quality

import org.scalatest.matchers.should.Matchers
import org.scalatest.wordspec.AnyWordSpec

class OptionalBooleansTest extends AnyWordSpec with Matchers {

  private def flagged(body: String): Seq[String] =
    OptionalBooleans.of(Seq("Example.scala" -> s"object Example {\n$body\n}")).map(_.written)

  "the rule" should {
    "flag every spelling of an optional Boolean" in {
      flagged("val a: Option[Boolean] = None") shouldBe Seq("Option[Boolean]")
      flagged("def f(flag: Option[Boolean] = None) = flag") shouldBe Seq("Option[Boolean]")
      flagged("val a: scala.Option[scala.Boolean] = None") shouldBe Seq("scala.Option[scala.Boolean]")
      flagged("val a: Option[java.lang.Boolean] = None") shouldBe Seq("Option[java.lang.Boolean]")
      flagged("val a: List[Option[Boolean]] = Nil") shouldBe Seq("Option[Boolean]")
      flagged("final case class R(a: Option[Boolean], b: Option[Boolean])") shouldBe Seq(
        "Option[Boolean]",
        "Option[Boolean]")
    }

    "leave other options, plain Booleans, comments and strings alone" in {
      flagged("val a: Boolean = true") shouldBe empty
      flagged("val a: Option[String] = None; val b: Option[BooleanFlag] = None") shouldBe empty
      flagged("val a: Either[Boolean, Unit] = Right(())") shouldBe empty
      flagged("val a: Map[String, Boolean] = Map.empty; val b: Set[Boolean] = Set.empty") shouldBe empty
      flagged("// Option[Boolean]\nval a = \"Option[Boolean]\"") shouldBe empty
    }

    "say where each one is" in {
      OptionalBooleans.of(Seq("A.scala" -> "object A {\n  val a = 1\n  val b: Option[Boolean] = None\n}")) shouldBe Seq(
        OptionalBooleans.Hit("A.scala", 3, "Option[Boolean]"))
    }

    "write the limit and a row per source" in {
      val hits = OptionalBooleans.of(
        Seq(
          "B.scala" -> "object B { val a: Option[Boolean] = None; val b: Option[Boolean] = None }",
          "A.scala" -> "object A"))
      OptionalBooleans.rows(hits) shouldBe Seq("limit\toptional-boolean\t0", "optional-boolean\tB.scala\t2")
    }
  }
}
