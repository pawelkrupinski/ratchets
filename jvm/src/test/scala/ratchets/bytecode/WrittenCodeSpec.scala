package ratchets.bytecode

import org.scalatest.matchers.should.Matchers
import org.scalatest.wordspec.AnyWordSpec

/** What WrittenCode reads of a source's text: its language by extension, and the comments, strings and characters it blanks,
  * the last of them unclosed at the end of the text.
  */
class WrittenCodeSpec extends AnyWordSpec with Matchers {

  "a source's language" should {
    "be Java for a .java file and Scala for any other" in {
      WrittenCode.Language.of("p/Client.java") shouldBe WrittenCode.Language.Java
      WrittenCode.Language.of("p/Client.scala") shouldBe WrittenCode.Language.Scala
    }
  }

  "the blanked text" should {
    "keep its lines and blank comments, strings and characters, a closed one or not" in {
      WrittenCode.blanked("val a = 1 // note") shouldBe "val a = 1        "
      WrittenCode.blanked("x = \"\"\"open\nmore") shouldBe "x =        \n    "
      WrittenCode.blanked("x = '\\n\n") shouldBe "x =    \n"
      WrittenCode.blanked("y = '\\") shouldBe "y =   "
      WrittenCode.blanked("c = 'a' + \"s\"") shouldBe "c =     +    "
    }
  }
}
