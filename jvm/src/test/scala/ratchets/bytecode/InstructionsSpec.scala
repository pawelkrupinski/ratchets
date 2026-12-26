package ratchets.bytecode

import scala.collection.mutable.ListBuffer

import org.scalatest.flatspec.AnyFlatSpec
import org.scalatest.matchers.should.Matchers

/** The wide forms of the instructions, which a compiler emits only for a method past 32 KB: written here as bytes. */
class InstructionsSpec extends AnyFlatSpec with Matchers {

  private def bytes(values: Int*): Array[Byte] = values.map(_.toByte).toArray
  private val Return = 0xb1

  private def offsets(code: Array[Byte]): Seq[Int] = {
    val seen = ListBuffer.empty[Int]
    Instructions.walk(code, seen += _, _ => (), _ => (), _ => ())
    seen.toSeq
  }

  "a `goto_w`" should "jump to its four-byte offset and never fall to the next instruction" in {
    val code = bytes(0xc8, 0, 0, 0, 10) ++ bytes(Return)
    Instructions.successors(code, 0) shouldBe Seq(10)
  }

  "a `jsr_w`" should "go to its subroutine and, as the subroutine returns, on to the next instruction" in {
    val code = bytes(0xc9, 0, 0, 0, 7) ++ bytes(Return)
    Instructions.successors(code, 0) shouldBe Seq(7, 5)
  }

  "a `wide` prefix" should "make `iinc` six bytes long and any other instruction four" in {
    offsets(bytes(0xc4, 0x84, 0, 1, 0, 2) ++ bytes(Return)) shouldBe Seq(0, 6)
    offsets(bytes(0xc4, 0x15, 0, 1) ++ bytes(Return)) shouldBe Seq(0, 4)
  }
}
