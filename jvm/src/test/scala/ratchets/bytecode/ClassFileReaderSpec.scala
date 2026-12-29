package ratchets.bytecode

import org.scalatest.matchers.should.Matchers
import org.scalatest.wordspec.AnyWordSpec

import java.io.{ByteArrayOutputStream, DataOutputStream}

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

    "have no superclass when it is the root of the hierarchy" in {
      read("java.lang.Object").shape.superName shouldBe ""
    }

    "name what a method loads as a method type or a method handle, and its dynamic call site that returns a primitive" in {
      val compiled = ClassReferences.read(loadingClass())
      compiled.name shouldBe "p.Gen"
      compiled.shape.methods.map(_.name) shouldBe Seq("m")
      // the handle's method (`java.lang.Object#m`) is the call the method makes by loading it
      compiled.shape.calls should contain("java.lang.Object#m")
      compiled.shape.methods.head.calls should contain("java.lang.Object#m")
      // the call site returns an int, so it names no interface the lambda implements
      compiled.shape.methods.head.lambdaTypes should be(empty)
    }

    "skip an instruction naming a constant the pool does not hold: index 0, or past its end" in {
      // `ldc 0; pop; ldc 200; pop` before the return
      val compiled = ClassReferences.read(loadingClass(Seq(0x12, 0, 0x57, 0x12, 200, 0x57)))
      compiled.shape.methods.head.calls should contain("java.lang.Object#m")
    }

    "be refused when the bytes are no class file" in {
      val refused = intercept[IllegalArgumentException](ClassReferences.read("not a class file".getBytes("UTF-8")))
      refused.getMessage shouldBe "not a class file"
    }
  }

  /** A class `p.Gen` written byte by byte (no JDK's class-file API: the specs run on every JDK the library supports) whose
    * method `m()V` loads a method type, a method handle, a dynamic constant and calls an invokedynamic returning `int`.
    */
  private def loadingClass(trailing: Seq[Int] = Nil): Array[Byte] = {
    val bytes = new ByteArrayOutputStream
    val out = new DataOutputStream(bytes)
    def utf8(text: String): Unit = { out.writeByte(1); out.writeUTF(text) }
    def pair(tag: Int, first: Int, second: Int): Unit = { out.writeByte(tag); out.writeShort(first); out.writeShort(second) }
    out.writeInt(0xcafebabe); out.writeShort(0); out.writeShort(65)
    out.writeShort(16) // the pool holds 15 entries
    utf8("p/Gen") // 1
    out.writeByte(7); out.writeShort(1) // 2: class p/Gen
    utf8("java/lang/Object") // 3
    out.writeByte(7); out.writeShort(3) // 4: class java/lang/Object
    utf8("m") // 5
    utf8("()V") // 6
    utf8("Code") // 7
    utf8("()I") // 8
    out.writeByte(16); out.writeShort(6) // 9: method type ()V
    pair(12, 5, 6) // 10: name and type m ()V
    pair(10, 4, 10) // 11: method Object.m
    out.writeByte(15); out.writeByte(6); out.writeShort(11) // 12: method handle (invokeStatic) of it
    pair(17, 0, 14) // 13: dynamic constant
    pair(12, 5, 8) // 14: name and type m ()I
    pair(18, 0, 14) // 15: invokedynamic returning int
    out.writeShort(0x21); out.writeShort(2); out.writeShort(4); out.writeShort(0); out.writeShort(0)
    out.writeShort(1) // one method
    out.writeShort(0x9); out.writeShort(5); out.writeShort(6); out.writeShort(1)
    val code = Array[Int](0x12, 9, 0x57, 0x12, 12, 0x57, 0x12, 13, 0x57, 0xba, 0, 15, 0, 0, 0x57) ++ trailing :+ 0xb1
    out.writeShort(7); out.writeInt(12 + code.length); out.writeShort(1); out.writeShort(0)
    out.writeInt(code.length); code.foreach(out.writeByte(_)); out.writeShort(0); out.writeShort(0)
    out.writeShort(0) // no class attributes
    bytes.toByteArray
  }
}
