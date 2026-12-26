package ratchets.config

import org.scalatest.matchers.should.Matchers
import org.scalatest.wordspec.AnyWordSpec

/** Where a block comment ends: past its closing mark, nested comments counted, or at the text's end when it never closes. */
class SourceTextTest extends AnyWordSpec with Matchers {

  "a block comment" should {
    "end past the mark closing it, the comments inside it nested" in {
      val text = "/* a /* b */ c */ val x"
      SourceText.blockCommentEnd(text, 0) shouldBe text.indexOf(" val x")
    }

    "end at the text's end when it never closes" in {
      val text = "val a = 1 /* never closed"
      SourceText.blockCommentEnd(text, text.indexOf("/*")) shouldBe text.length
    }
  }
}
