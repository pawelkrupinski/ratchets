package ratchets.quality

import org.scalatest.matchers.should.Matchers
import org.scalatest.wordspec.AnyWordSpec
import scala.meta.*
import scala.meta.transversers.XtensionCollectionLikeUI

/** How a definition's `for`s are read from their text alone: a generator proven a collection is a loop, a generator proven an
  * Option runs a `for ... do` at most once, anything else sequences an effect.
  */
class MixedDecisionsTest extends AnyWordSpec with Matchers {

  private def tree(source: String): Tree = MethodMeasures.parse("Example.scala", source).fold(why => fail(why), identity)

  /** The reading of the one object in `source`, over the `for` it holds. */
  private def sequencing(parameters: String, generator: String, prelude: String = ""): Boolean = {
    val source = tree(s"object A { def f($parameters) = { $prelude; for { $generator } yield 1 } }")
    val loop = source.collect { case f: Term.ForYield => f }.head
    MixedDecisions.in(source).sequences(loop)
  }

  private def single(parameters: String, generator: String, prelude: String = "", declared: Boolean = false): Boolean = {
    val source = tree(s"object A { def f($parameters) = { $prelude; for { $generator } println(1) }; def find(id: Int): Option[Int] = None }")
    val loop = source.collect { case f: Term.For => f }.head
    MixedDecisions.in(source, if (declared) MixedDecisions.Declared.in(source) else MixedDecisions.Declared.Nothing).single(loop)
  }

  "a for ... yield" should {
    "sequence an effect when its generator proves no collection" in {
      sequencing("", "x <- fetch()") shouldBe true
      sequencing("", "(x, y) <- fetch()") shouldBe true
      sequencing("xs: Seq[Int]", "x <- fetch(xs)") shouldBe true
    }

    "be a loop over a collection the text proves" in {
      sequencing("", "x <- List(1, 2)") shouldBe false
      sequencing("", "(x, y) <- List(1 -> 2)") shouldBe false
      sequencing("", "x <- Vector.empty[Int]") shouldBe false
      sequencing("", "x <- scala.collection.immutable.Vector(1)") shouldBe false
      sequencing("", "x <- Nil") shouldBe false
      sequencing("n: Int", "x <- 1 to n") shouldBe false
      sequencing("xs: Seq[Int]", "x <- xs") shouldBe false
      sequencing("xs: Seq[Int]", "x <- xs.map(_ + 1)") shouldBe false
      sequencing("xs: Seq[Int]", "x <- xs ++ xs") shouldBe false
      sequencing("xs: Seq[Int]", "x <- xs.toList") shouldBe false
      sequencing("", "x <- (fetch(): List[Int])") shouldBe false
      sequencing("", "x <- { log(); List(1) }") shouldBe false
    }

    "sequence an effect for a right-hand side of a shape the text cannot read" in {
      sequencing("c: Boolean, xs: List[Int]", "x <- if (c) xs else xs") shouldBe true
    }

    "read a collection through the val it is bound to, and through typed names of every shape" in {
      sequencing("", "x <- items", prelude = "val items = List(1)") shouldBe false
      sequencing("", "x <- items", prelude = "val items = other; val other = Nil") shouldBe false
      sequencing("", "x <- items", prelude = "val items: scala.List[Int] = fetch()") shouldBe false
      sequencing("items: => List[Int]", "x <- items") shouldBe false
      sequencing("items: Int*", "x <- items") shouldBe false
      sequencing("items: Option[Int]", "x <- items") shouldBe true
    }

    "stop following bound names past the depth it follows" in {
      val chain = (1 to 8).map(n => s"val a$n = a${n + 1}").mkString("; ") + "; val a9 = Nil"
      sequencing("", "x <- a1", prelude = chain) shouldBe true
    }
  }

  "a for whose first enumerator is no generator" should {
    "neither sequence nor run once" in {
      val source = tree("object A { def f(xs: List[Int]) = { for { y = 1; x <- xs } yield y; for { y = 1; x <- xs } println(y) } }")
      val reading = MixedDecisions.in(source)
      reading.sequences(source.collect { case f: Term.ForYield => f }.head) shouldBe false
      reading.single(source.collect { case f: Term.For => f }.head) shouldBe false
    }
  }

  "a for ... do" should {
    "run once when its generator is proven an Option" in {
      single("", "x <- Some(1)") shouldBe true
      single("", "(x, y) <- Some(1 -> 2)") shouldBe true
      single("xs: Seq[Int]", "x <- xs.headOption") shouldBe true
      single("maybe: Option[Int]", "x <- maybe") shouldBe true
      single("maybe: Option[Int]", "x <- maybe.map(_ + 1)") shouldBe true
      single("maybe: Option[Int]", "x <- maybe.map(_ + 1)(ordering)") shouldBe true
      single("maybe: Option[Int]", "x <- maybe[Int]") shouldBe true
      single("", "x <- (fetch(): Option[Int])") shouldBe true
      single("", "x <- { log(); Some(1) }") shouldBe true
      single("", "x <- found", prelude = "val found = Some(1)") shouldBe true
    }

    "run once when it calls a def of the same file declared an Option, plain or through its own object" in {
      single("", "x <- find(1)", declared = true) shouldBe true
      single("", "x <- A.find(1)", declared = true) shouldBe true
      single("", "x <- this.find(1)", declared = true) shouldBe true
    }

    "be a loop when nothing proves an Option" in {
      single("", "x <- find(1)") shouldBe false
      single("", "x <- other.find(1)", declared = true) shouldBe false
      single("xs: Seq[Int]", "x <- xs.map(_ + 1)") shouldBe false
      single("", "x <- fetch()") shouldBe false
      single("", "x <- List(1)") shouldBe false
      single("", "x <- { log(); other }") shouldBe false
    }
  }

  "a for with a case generator or other shapes the text cannot prove" should {
    "read a case generator as its right-hand side: a collection loops, anything else sequences an effect" in {
      sequencing("", "case Some(x) <- fetch()") shouldBe true
      sequencing("", "case (x, y) <- List(1 -> 2)") shouldBe false
      single("", "case Some(x) <- Some(Some(1))") shouldBe true
      single("", "case Some(x) <- fetch()") shouldBe false
    }

    "not prove a collection by an operator that holds none, or by a call of a call, or a tuple's type" in {
      sequencing("", "x <- fetch() + other()") shouldBe true
      sequencing("", "x <- fetch()()") shouldBe true
      sequencing("", "x <- (fetch(): (Int, Int))") shouldBe true
      sequencing("xs: Seq[Int]", "x <- fetch() ++ xs") shouldBe false
    }

    "not prove an option by an operator, an own call on a receiver that is no name, or an unknown block" in {
      single("", "x <- fetch() + other()") shouldBe false
      single("", "x <- fetch().find(1)", declared = true) shouldBe false
      single("", "x <- { log(); fetch() }") shouldBe false
      single("", "x <- this.find(1)", declared = true) shouldBe true
    }
  }
}
