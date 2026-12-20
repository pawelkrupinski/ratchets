package ratchets.quality

import org.scalatest.matchers.should.Matchers
import org.scalatest.wordspec.AnyWordSpec

class ListEmptiesTest extends AnyWordSpec with Matchers {

  private def flagged(body: String): Seq[String] =
    ListEmpties.of(Seq("Example.scala" -> s"object Example {\n$body\n}")).map(_.written)

  "the rule" should {
    "flag every spelling of an empty List" in {
      flagged("val a = List.empty") shouldBe Seq("List.empty")
      flagged("val a = List.empty[Int]") shouldBe Seq("List.empty")
      flagged("val a: List[Int] = List()") shouldBe Seq("List()")
      flagged("val a = List[Int]()") shouldBe Seq("List[Int]()")
      flagged("val a = scala.List.empty[Int]") shouldBe Seq("scala.List.empty")
      flagged("val a = xs.foldLeft(List.empty[Int])((acc, x) => x :: acc)") shouldBe Seq("List.empty")
      flagged("def f(xs: List[Int]) = xs match { case List() => 0; case _ => 1 }") shouldBe Seq("List()")
    }

    "leave Nil, a List with elements, other collections, comments and strings alone" in {
      flagged("val a: List[Int] = Nil") shouldBe empty
      flagged("val a = xs.foldLeft[List[Int]](Nil)((acc, x) => x :: acc)") shouldBe empty
      flagged("val a = List(1, 2)") shouldBe empty
      flagged("def f(xs: List[Int]) = xs match { case List(x) => x; case _ => 1 }") shouldBe empty
      flagged("val a = Vector.empty[Int]; val b = Seq(); val c = Set.empty") shouldBe empty
      flagged("// List.empty and List()\nval a = \"List.empty\"") shouldBe empty
    }

    "say where each one is" in {
      ListEmpties.of(Seq("A.scala" -> "object A {\n  val a = 1\n  val b = List.empty[Int]\n}")) shouldBe Seq(
        ListEmpties.Hit("A.scala", 3, "List.empty"))
    }

    "write a row per source and the floor's count" in {
      val hits =
        ListEmpties.of(Seq("B.scala" -> "object B { val a = List(); val b = List.empty }", "A.scala" -> "object A"))
      ListEmpties.rows(2, hits) shouldBe Seq(
        "scanned\tlist-empty-sources\t2",
        "limit\tlist-empty\t0",
        "list-empty\tB.scala\t2"
      )
    }
  }
}
