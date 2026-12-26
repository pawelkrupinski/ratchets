package ratchets.bytecode

import org.scalatest.flatspec.AnyFlatSpec
import org.scalatest.matchers.should.Matchers

/** The descriptors a call is made with, read off a method's call table. */
class SiteCalleesSpec extends AnyFlatSpec with Matchers {

  private val method = ClassReferences.Method(
    "m", "()V", isPrivate = false, uses = Set.empty, calls = Set.empty,
    siteDescriptors = Map(("find", 7) -> Set("()V", "(I)V")))

  "the descriptors of a call" should "be those the table holds for its name and line, those taking no argument for a `()`-named call" in {
    SiteCallees.descriptorsOf(method, "find", 7) shouldBe Set("()V", "(I)V")
    SiteCallees.descriptorsOf(method, "find()", 7) shouldBe Set("()V")
  }

  they should "be none for a call the table does not hold" in {
    SiteCallees.descriptorsOf(method, "find", 8) shouldBe Set.empty[String]
    SiteCallees.descriptorsOf(method, "other", 7) shouldBe Set.empty[String]
  }
}
