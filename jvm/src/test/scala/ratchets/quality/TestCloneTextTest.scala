package ratchets.quality

import ratchets.quality.TestCloneText.Code
import org.scalatest.matchers.should.Matchers
import org.scalatest.wordspec.AnyWordSpec

/** Reading test source as code only (TestCloneText.Code): comments and string contents masked, so the words, brackets and
  * statements are the code's, however a text ends.
  */
class TestCloneTextTest extends AnyWordSpec with Matchers {

  private def words(text: String): Seq[String] = Code(text).words.map(_.text)

  "the code of a text" should {
    "leave the words of the code, never those of a comment or of a string, an interpolation's code included" in {
      words("val a = 1 // a note on a\nval b = /* block */ 2") shouldBe Seq("val", "a", "val", "b")
      words("val a = s\"text ${ g({ 1 }) } more\"\nval b = 2") shouldBe Seq("val", "a", "s", "val", "b")
      words("val a = s\"${ \"inner\" + x }\"") shouldBe Seq("val", "a", "s")
    }

    "end a comment or a string at the end of the text without a line break or a closing quote" in {
      words("val a = 1 // a note without a line break") shouldBe Seq("val", "a")
      words("val a = \"\"\"never closed.") shouldBe Seq("val", "a")
      words("val a = \"\"\"closed at the end\"\"\"") shouldBe Seq("val", "a")
      words("val a = \"\"\"closed\"\"\"\"") shouldBe Seq("val", "a")
      words("val a = 'x' + '\\n' + \"unclosed.") shouldBe Seq("val", "a")
      words("val a = 'sym + b") shouldBe Seq("val", "a", "sym", "b")
    }

    "keep a statement going over a line break before a word that continues it, even at the end of the text" in {
      Code("result\nshouldBe 1").statements should have size 1
      Code("result\nelse").statements should have size 1
      Code("first\nsecond").statements should have size 2
    }

    "give each argument of a call and each named argument's label" in {
      val code = Code("f(a, name = b, c)")
      code.arguments.map(s => code.text.substring(s.start, s.end).trim) shouldBe Seq("a", "name = b", "c")
      code.argumentLabels.map((from, to) => code.text.substring(from, to)) shouldBe Seq("name =")
    }
  }
}
