package ratchets.testsupport

import org.scalatest.exceptions.TestFailedException
import org.scalatest.matchers.should.Matchers
import org.scalatest.wordspec.AnyWordSpec

/** A rewrite's proof that it changed nothing ([[Equivalence]]): a frozen implementation and its rewrite compared over a
  * corpus, line for line, after proving the comparison catches a deliberately broken reading of each side.
  */
class EquivalenceTest extends AnyWordSpec with Matchers {

  private val addresses = Seq("bc1qexample", "0xAbC Def", "T9yD14Nj9j7xAB4dbGeiX9h8unkKHxuWwb", "")

  // the frozen side and a rewrite of it reading alike: the length and the words, as lines
  private val frozen: String => Seq[String] = address =>
    Seq(s"length ${address.length}") ++ address.split(" ").filter(_.nonEmpty).map("word " + _)
  private val rewritten: String => Seq[String] = address =>
    Seq(s"length ${address.length}") ++ address.split("\\s+").toSeq.filter(_.nonEmpty).map(word => s"word $word")

  private def failureOf(assertion: => Any): String = (the[TestFailedException] thrownBy assertion).getMessage

  "assertEquivalent" should {
    "pass, saying how many inputs and distinct readings it compared, when both sides read every input alike" in {
      val verdict = Equivalence.assertEquivalent(addresses, frozen, rewritten, minimum = 4)
      (verdict.compared, verdict.distinct, verdict.mismatched) shouldBe ((4, 4, 0))
    }

    "fail, naming the input and the lines each side alone read, when one input reads differently" in {
      val drifted: String => Seq[String] =
        address => if (address == "0xAbC Def") Seq("length 9", "word 0xabc", "word Def") else rewritten(address)
      val message = failureOf(Equivalence.assertEquivalent(addresses, frozen, drifted, minimum = 1))
      message should include("1 of 4 inputs read differently")
      message should include("0xAbC Def\n    was word 0xAbC\n    now word 0xabc")
    }

    "show both sides in full when they hold the same lines in another order" in {
      val reordered: String => Seq[String] = address => rewritten(address).reverse
      val message = failureOf(Equivalence.assertEquivalent(addresses, frozen, reordered, minimum = 1))
      message should include("0xAbC Def\n    was length 9\n        word 0xAbC\n        word Def")
    }

    "refuse one function handed as both sides" in {
      failureOf(Equivalence.assertEquivalent(addresses, rewritten, rewritten, minimum = 1)) should
        include("it compares a side with itself")
    }

    "refuse an empty corpus, whatever its minimum" in {
      failureOf(Equivalence.assertEquivalent(Seq.empty[String], frozen, rewritten, minimum = 0)) should
        include("holds 0 inputs, fewer than the 1 it must")
    }

    "refuse a corpus smaller than its minimum" in {
      failureOf(Equivalence.assertEquivalent(addresses, frozen, rewritten, minimum = 5)) should
        include("holds 4 inputs, fewer than the 5 it must")
    }

    "refuse a reading that is the same for every input" in {
      failureOf(
        Equivalence.assertEquivalent(addresses, (_: String) => Seq("ok"), (_: String) => Seq("ok"), minimum = 1)) should
        include("every one of the 4 inputs reads the same")
    }

    "refuse before comparing when a side's broken reading goes uncaught" in {
      // a frozen side that already reads the first input as the new side's break would: the break cannot show
      val first = addresses.head
      val readsTheBreak: String => Seq[String] =
        address => if (address == first) Equivalence.broken(rewritten, first)(first) else frozen(address)
      failureOf(Equivalence.assertEquivalent(addresses, readsTheBreak, rewritten, minimum = 1)) should
        include(s"the comparison missed the new side's deliberately broken reading of $first: it asserts nothing")
    }
  }

  "the self-check" should {
    "catch each side's deliberately broken reading of the first input, one mismatch apiece" in {
      Equivalence
        .compare(addresses.take(1), frozen, Equivalence.broken(rewritten, addresses.head))
        .mismatched shouldBe 1
      Equivalence.compare(addresses, Equivalence.broken(frozen, addresses.head), rewritten).mismatched shouldBe 1
    }

    "break only the broken input's first line, or add one to an empty reading" in {
      val broken = Equivalence.broken(frozen, "0xAbC Def")
      broken("0xAbC Def") should not equal frozen("0xAbC Def")
      broken("0xAbC Def").tail shouldBe frozen("0xAbC Def").tail
      broken("bc1qexample") shouldBe frozen("bc1qexample")
      Equivalence.broken((_: String) => Seq.empty[String], "x")("x") shouldBe Seq("<deliberately broken>")
    }
  }
}
