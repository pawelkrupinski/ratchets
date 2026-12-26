package ratchets.bytecode

import org.scalatest.matchers.should.Matchers
import org.scalatest.wordspec.AnyWordSpec

import java.io.{ByteArrayInputStream, ByteArrayOutputStream, DataInputStream, DataOutputStream}

/** The constant pool read from the bytes the class-file format gives it, written here entry by entry. */
class ConstantPoolSpec extends AnyWordSpec with Matchers {

  private def pool(count: Int)(entries: DataOutputStream => Unit): ConstantPool = {
    val bytes = new ByteArrayOutputStream
    val out = new DataOutputStream(bytes)
    out.writeShort(count)
    entries(out)
    ConstantPool.read(new DataInputStream(new ByteArrayInputStream(bytes.toByteArray)))
  }

  "an operand" should {
    "read as ? when its constant is none of a string, an int or a class" in {
      val read = pool(3) { out =>
        out.writeByte(4) // a float
        out.writeInt(java.lang.Float.floatToIntBits(1.5f))
        out.writeByte(3) // an int
        out.writeInt(7)
      }
      read.operandText(1) shouldBe "?"
      read.operandText(2) shouldBe "#7"
    }
  }

  "an entry with a tag the format does not define" should {
    "be refused, naming the tag" in {
      val refused = intercept[IllegalArgumentException](pool(2)(_.writeByte(2)))
      refused.getMessage shouldBe "constant pool tag 2"
    }
  }
}
