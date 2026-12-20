package ratchets.config

import org.scalatest.matchers.should.Matchers
import org.scalatest.wordspec.AnyWordSpec

/** The measure rules that default to off or to the library's own reading: each is a row, each is checked at the read. */
class MeasureRulesTest extends AnyWordSpec with Matchers {

  private val why = "a stated reason of more than twenty characters"

  "no row" should {
    "leave the optional measures off and the parameters rule at its default" in {
      val rules = MeasureRules.parse(Nil)
      rules.idNames shouldBe empty
      rules.testTrees shouldBe empty
      rules.testMethodLines shouldBe None
      rules.parametersRule shouldBe ParametersRule.Dependencies
    }
  }

  "the optional rows" should {
    "be read: id names and test trees (several), a test method limit and a parameters rule (one)" in {
      val rules = MeasureRules.parse(
        Seq(
          s"id-name\tcitySlug\t$why", s"id-name\tvenueSlug\t$why", s"test-tree\tsrc/it/scala\t$why",
          s"test-method-lines\t50\t$why", s"parameters-rule\tcollaborators\t$why"))
      rules.idNames shouldBe Set("citySlug", "venueSlug")
      rules.testTrees shouldBe Seq("src/it/scala")
      rules.testMethodLines shouldBe Some(50)
      rules.parametersRule shouldBe ParametersRule.Collaborators
    }

    "be refused when the value is none of the choices, or the row is given twice" in {
      an[IllegalArgumentException] should be thrownBy MeasureRules.parse(Seq(s"test-method-lines\tmany\t$why"))
      an[IllegalArgumentException] should be thrownBy MeasureRules.parse(Seq(s"test-method-lines\t0\t$why"))
      an[IllegalArgumentException] should be thrownBy MeasureRules.parse(Seq(s"parameters-rule\tsyntax\t$why"))
      an[IllegalArgumentException] should be thrownBy MeasureRules.parse(
        Seq(s"parameters-rule\tdependencies\t$why", s"parameters-rule\tcollaborators\t$why"))
      an[IllegalArgumentException] should be thrownBy MeasureRules.parse(
        Seq(s"id-name\tcitySlug\t$why", s"id-name\tcitySlug\t$why"))
    }
  }
}
