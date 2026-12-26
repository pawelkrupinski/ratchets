package ratchets.bytecode

import org.scalatest.matchers.should.Matchers
import org.scalatest.wordspec.AnyWordSpec

/** The text a captured exemption-slack subject is written as and read back from (ExemptionSlackCapture). */
class ExemptionSlackCaptureSpec extends AnyWordSpec with Matchers {

  // the captured types the expectations compare, which carry no CanEqual of their own
  private given CanEqual[ClassReferences.Field, ClassReferences.Field] = CanEqual.derived
  private given CanEqual[ClassReferences.Method, ClassReferences.Method] = CanEqual.derived
  private given CanEqual[ExemptionSlack.Subject, ExemptionSlack.Subject] = CanEqual.derived
  private val kept = Set("a.Store", "a.Seed")
  private val compiled = Seq(
    ClassReferences.Compiled(
      "a.Zed",
      Set("a.Store"),
      ClassReferences.Shape.empty.copy(
        fields = Seq(ClassReferences.Field("seed", isStatic = true, isFinal = false, Seq("a.Seed", "b.Other", "a.Store"))),
        methods = Seq(
          ClassReferences.Method(
            "run",
            "()V",
            isPrivate = true,
            Set("a.Store", "b.Other"),
            Set("a.Store#get", "b.Other#put")))
      )
    ),
    ClassReferences.Compiled("a.Asker", Set.empty)
  )

  "compiledLines" should {
    "write each class sorted by name, keeping only the names `keep` accepts (a call by its owner)" in {
      ExemptionSlackCapture.compiledLines(compiled, kept) shouldBe Seq(
        "class\ta.Asker",
        "class\ta.Zed",
        "field\tseed\ttrue\tfalse\ta.Seed a.Store",
        "method\trun\t()V\ttrue\ta.Store\ta.Store#get")
    }
  }

  "readCompiled" should {
    "read class, field and method lines back, ignoring other lines, and keep an empty class" in {
      val lines = ExemptionSlackCapture.compiledLines(compiled, kept)
      val read = ExemptionSlackCapture.readCompiled("subject\tx\tfrozen" +: lines)
      read.map(_.name) shouldBe Seq("a.Asker", "a.Zed")
      val zed = read.last
      zed.uses shouldBe Set("a.Store")
      zed.shape.fields shouldBe Seq(ClassReferences.Field("seed", isStatic = true, isFinal = false, Seq("a.Seed", "a.Store")))
      zed.shape.methods shouldBe Seq(
        ClassReferences.Method("run", "()V", isPrivate = true, Set("a.Store"), Set("a.Store#get")))
      read.head.shape.fields shouldBe Nil
    }

    "read nothing from lines holding no class" in {
      ExemptionSlackCapture.readCompiled(Seq("target\tx")) shouldBe Nil
    }

    "read a field or method line before any class line as nothing" in {
      ExemptionSlackCapture.readCompiled(Seq("field\tf\ttrue\ttrue\t", "method\tm\t()V\tfalse\t\t")) shouldBe Nil
    }
  }

  "write and read" should {
    def subject(source: ExemptionSlack.Source) = ExemptionSlack.Subject(
      "a.Asker",
      source,
      Set("a.Store", "a.Seed"),
      Seq(compiled.head.copy(uses = Set("a.Store"))),
      Map("a.Store$1" -> "a.Store", "a.Store" -> "a.Store", "a.Seed" -> "a.Seed"),
      Set("a.Provider" -> "a.Store"),
      Map("a.Seed" -> "reads the seed"),
      Map("a.Holder" -> Set("a.Asker", "a.Store"))
    )

    "round-trip a frozen subject" in {
      val s = subject(ExemptionSlack.Frozen)
      val lines = ExemptionSlackCapture.write(s)
      lines.head shouldBe "subject\ta.Asker\tfrozen"
      lines should contain("required\ta.Seed\treads the seed")
      lines should contain("maps\ta.Store$1\ta.Store")
      lines should contain("hands-out\ta.Provider\ta.Store")
      lines should contain("fan-out\ta.Holder\ta.Asker a.Store")
      val read = ExemptionSlackCapture.read(lines)
      read.copy(compiled = Nil) shouldBe s.copy(compiled = Nil)
      read.compiled.map(_.name) shouldBe Seq("a.Zed")
      read.compiled.head.shape.methods.map(_.calls) shouldBe Seq(Set("a.Store#get"))
    }

    "round-trip an exempted subject with its kind" in {
      val lines = ExemptionSlackCapture.write(subject(ExemptionSlack.Exempted("wiring")))
      lines.head shouldBe "subject\ta.Asker\texemption wiring"
      ExemptionSlackCapture.read(lines).source shouldBe ExemptionSlack.Exempted("wiring")
    }

    "refuse lines with no subject line" in {
      val e = intercept[IllegalArgumentException](ExemptionSlackCapture.read(Seq("target\ta.Store")))
      e.getMessage should include("no subject line")
    }
  }
}
