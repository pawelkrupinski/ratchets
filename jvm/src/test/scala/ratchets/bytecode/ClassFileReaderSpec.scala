package ratchets.bytecode

import org.scalatest.matchers.should.Matchers
import org.scalatest.wordspec.AnyWordSpec

/** The class-file reader over the JDK's own classes (their bytes are on every machine that runs the specs): a constant
  * field's attributes skipped, the constants a lambda's bootstrap names, and bytes that are no class file refused.
  */
class ClassFileReaderSpec extends AnyWordSpec with Matchers {

  private def read(name: String): ClassReferences.Compiled = {
    val stream = ClassLoader.getSystemResourceAsStream(name.replace('.', '/') + ".class")
    withClue(s"the bytes of $name")(stream should not be null)
    try ClassReferences.read(stream.readAllBytes())
    finally stream.close()
  }

  "a class file" should {
    "name its class, its static final fields and the types its fields hold, past the attributes it does not read" in {
      val integer = read("java.lang.Integer")
      integer.name shouldBe "java.lang.Integer"
      val maxValue = integer.shape.fields.find(_.name == "MAX_VALUE").get
      (maxValue.isStatic, maxValue.isFinal) shouldBe ((true, true))
      val digits = integer.shape.fields.find(_.name == "value").get
      (digits.isStatic, digits.isFinal) shouldBe ((false, true))
      integer.shape.methods.map(_.name) should contain allOf ("parseInt", "valueOf", "<init>")
    }

    "read a class whose lambdas name method handles and method types, keeping the calls of the lambda bodies" in {
      val collectors = read("java.util.stream.Collectors")
      collectors.shape.methods.map(_.name) should contain("toList")
      collectors.shape.methods.flatMap(_.calls) should contain("java.util.Objects#requireNonNull")
    }

    "be refused when the bytes are no class file" in {
      val refused = intercept[IllegalArgumentException](ClassReferences.read("not a class file".getBytes("UTF-8")))
      refused.getMessage shouldBe "not a class file"
    }
  }
}
