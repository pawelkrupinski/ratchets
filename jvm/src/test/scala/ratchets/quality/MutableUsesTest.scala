package ratchets.quality

import org.scalatest.matchers.should.Matchers
import org.scalatest.wordspec.AnyWordSpec
import ratchets.config.OptInKind

/** The mutable-field, escaping-mutable and captured-var kinds against the compiler: MutableUseShapes is compiled with
  * these tests, and the kinds must flag exactly the lines it marks, reading its TASTy as the real measure reads a module's.
  */
class MutableUsesTest extends AnyWordSpec with Matchers {

  private val fixture = new TastyFixture("jvm/src/test/scala/ratchets/quality/MutableUseShapes.scala", Seq("MutableUseShapes"), MutableUseShapes.getClass)
  import fixture.{lineOf, marked, reading}

  private def sourcePath: String = reading.mutableUses.values.fields.headOption.map(_.at.path).getOrElse(fail("no field"))

  private def held(kinds: Set[OptInKind], allowed: Set[String] = Set.empty): TastyRules.Reading =
    reading.heldOver(kinds, Set(sourcePath), allowed, Set.empty)

  private def findings(kinds: Set[OptInKind], kind: String, allowed: Set[String] = Set.empty): Seq[(Int, String)] =
    held(kinds, allowed).explained.filter(_.startsWith(s"$kind\t")).map { line =>
      val columns = line.split('\t')
      (columns(3).split(':').last.toInt, columns(4))
    }

  "mutable-field" should {
    val fields = findings(Set(OptInKind.MutableField), MutableFields.Kind)

    "flag exactly the service state callbacks change and the accumulators, not the fields it must leave" in {
      marked("field") should have size 10
      fields.map(_._1) shouldBe marked("field")
    }

    "say which of the two each field is, and what to do" in {
      fields.toMap.apply(lineOf("private var last = 0 // field")) shouldBe
        "last: Int: service state changed from callbacks; give it one owner (an atomic over an immutable value, or a queue its one writer drains)"
      fields.toMap.apply(lineOf("var count = 0 // field")) shouldBe
        "count: Int: an accumulator in an object built per call, only added to; fold into a value and return it"
    }

    "leave out the test-kit modules" in {
      reading.heldOver(Set(OptInKind.MutableField), Set(sourcePath), Set.empty, Set(sourcePath.split('/').head)).rows
        .filter(_.startsWith(s"${MutableFields.Kind}\t")) shouldBe empty
    }
  }

  "escaping-mutable" should {
    "flag exactly the values captured by later code, the mutable keys and the case classes' mutable fields" in {
      marked("escaping") should have size 5
      findings(Set(OptInKind.EscapingMutable), MutableEscapes.EscapingKind).map(_._1).sorted shouldBe marked("escaping")
    }

    "say what escapes, and how" in {
      val said = findings(Set(OptInKind.EscapingMutable), MutableEscapes.EscapingKind).toMap
      said(lineOf("val buffer = mutable.ArrayBuffer.from(values) // escaping")) shouldBe
        "buffer: ArrayBuffer[Int]: made here and used by code that runs later, on another thread; hand that code an immutable copy, or let it make and own the value"
      said(lineOf("val byBytes")) shouldBe
        "Map[Array[Byte], Int]: a mutable value as a map key or set element; its hash moves when it changes"
      said(lineOf("final case class Fingerprint")) shouldBe
        "bytes: Array[Byte]: a mutable value in a case class, shared by its equality, hash and copies; hold an immutable one"
    }

    "leave a type a mutable-allowed row names, and what mutable-signature counts when it is on" in {
      findings(Set(OptInKind.EscapingMutable), MutableEscapes.EscapingKind, Set("ArrayList")).map(_._1) should not contain
        lineOf("val document = new java.util.ArrayList")
      val both = findings(Set(OptInKind.EscapingMutable, OptInKind.MutableSignature), MutableEscapes.EscapingKind).map(_._1)
      both should contain noneOf (lineOf("final case class Fingerprint"), lineOf("final case class Tags"))
      both should have size 3
    }
  }

  "captured-var" should {
    "flag exactly the vars code that runs later uses: once a way it runs later" in {
      val captured = findings(Set(OptInKind.CapturedVar), MutableEscapes.CapturedKind).map(_._1)
      marked("captured") should have size 4
      captured shouldBe (marked("captured") ++ marked("captured twice").flatMap(line => Seq(line, line))).sorted
    }

    "say how the code runs later" in {
      val said = findings(Set(OptInKind.CapturedVar), MutableEscapes.CapturedKind)
      said.filter(_._1 == lineOf("var both = 0")).map(_._2) shouldBe Seq(
        "both: a var used by code that runs in a lazy collection's later step; a fold, a scan or a value handed on says it without a var",
        "both: a var used by code that runs later, on another thread or after its method returns; a fold, a scan or a value handed on says it without a var")
      said.find(_._1 == lineOf("var seen = 0")).map(_._2) shouldBe
        Some("seen: a var used by code that runs inside an effect; a fold, a scan or a value handed on says it without a var")
    }
  }

  "the kinds" should {
    "be off without their opt-in rows, and write their floor and limit with them" in {
      val test = "class A\n"
      for (kind <- Seq(MutableFields.Kind, MutableEscapes.EscapingKind, MutableEscapes.CapturedKind)) {
        ReportedRows.of(kind, "", test) shouldBe empty
        ReportedRows.of(kind, s"opt-in\t$kind\tmutable values are held in this repository\n", test) shouldBe
          Seq(s"scanned\t$kind-tasty-files\t0", s"limit\t$kind\t0")
      }
    }

    "count one row a source, with the floor and the limit" in {
      held(Set(OptInKind.MutableField)).rows.filter(_.contains(MutableFields.Kind)) shouldBe Seq(
        s"scanned\t${MutableFields.Kind}-tasty-files\t1", s"limit\t${MutableFields.Kind}\t0", s"${MutableFields.Kind}\t$sourcePath\t10")
    }
  }
}
