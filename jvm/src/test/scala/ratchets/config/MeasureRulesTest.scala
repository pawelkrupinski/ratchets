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
      rules.optIns shouldBe empty
      rules.implicitAllowed shouldBe empty
    }
  }

  "an implicit-allowed row" should {
    "name a type by its last name, which is how it is matched" in {
      val rows = Seq(s"implicit-allowed\tTrace\t$why", s"implicit-allowed\t=:=\t$why")
      MeasureRules.parse(rows).implicitAllowed shouldBe Set("Trace", "=:=")
      Seq("zio.Trace", "Tag[A]").foreach { name =>
        val refused = intercept[IllegalArgumentException](MeasureRules.parse(Seq(s"implicit-allowed\t$name\t$why")))
        refused.getMessage should include("a type's last name")
      }
    }
  }

  "a mutable-allowed row" should {
    "name a type by its last name, refusing a qualified one" in {
      MeasureRules.parse(Seq(s"mutable-allowed\tBsonDocument\t$why")).mutableAllowed shouldBe Set("BsonDocument")
      val refused = intercept[IllegalArgumentException](MeasureRules.parse(Seq(s"mutable-allowed\torg.bson.BsonDocument\t$why")))
      refused.getMessage should include("`mutable-allowed` takes a type's last name")
    }
  }

  "an opt-in row" should {
    "turn its kind on" in {
      MeasureRules.parse(Seq(s"opt-in\thand-release\t$why")).optIns shouldBe Set(OptInKind.HandRelease)
      MeasureRules.parse(Seq(s"opt-in\timplicit-use\t$why")).optIns shouldBe Set(OptInKind.ImplicitUse)
      MeasureRules.parse(Seq(s"opt-in\tmutable-sink\t$why")).optIns shouldBe Set(OptInKind.MutableSink)
      MeasureRules.parse(Seq(s"opt-in\tpass-through\t$why")).optIns shouldBe Set(OptInKind.PassThrough)
      MeasureRules.parse(Seq(s"opt-in\tobject-state\t$why")).optIns shouldBe Set(OptInKind.ObjectState)
      MeasureRules.parse(Seq(s"opt-in\tmutable-signature\t$why")).optIns shouldBe Set(OptInKind.MutableSignature)
      MeasureRules.parse(Seq(s"opt-in\tmutable-field\t$why")).optIns shouldBe Set(OptInKind.MutableField)
      MeasureRules.parse(Seq(s"opt-in\tescaping-mutable\t$why")).optIns shouldBe Set(OptInKind.EscapingMutable)
      MeasureRules.parse(Seq(s"opt-in\tcaptured-var\t$why")).optIns shouldBe Set(OptInKind.CapturedVar)
    }

    "be refused for a kind that is no opt-in one, or given twice" in {
      val unknown = intercept[IllegalArgumentException](MeasureRules.parse(Seq(s"opt-in\tprintln\t$why")))
      unknown.getMessage shouldBe "measure-rules.tsv: `opt-in` names `captured-var` or `escaping-mutable` or `hand-release` or `implicit-use` or `mutable-field` or `mutable-signature` or `mutable-sink` or `object-state` or `pass-through`, not `println`"
      an[IllegalArgumentException] should be thrownBy MeasureRules.parse(
        Seq(s"opt-in\thand-release\t$why", s"opt-in\thand-release\t$why"))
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

  "a refused row" should {
    "say which: an unknown kind with its line, an empty profile entry, a controller row without its two others" in {
      val unknown = intercept[IllegalArgumentException](MeasureRules.parse(Seq(s"# a comment", s"nonsense\tvalue\t$why")))
      unknown.getMessage should (include("line 2").and(include("unknown row kind `nonsense`")))
      val empty = intercept[IllegalArgumentException](MeasureRules.parse(Seq(s"profile\tzio,,quill\t$why")))
      empty.getMessage shouldBe "measure-rules.tsv: `profile` names an empty value"
      val partial = intercept[IllegalArgumentException](MeasureRules.parse(Seq(s"controller-type\tweb.Controller\t$why")))
      partial.getMessage should include("come together")
    }

    "read the three controller rows together as the controllers" in {
      val rules = MeasureRules.parse(
        Seq(
          s"controller-type\tweb.Controller\t$why",
          s"route-interpreter\tweb.Routes\t$why",
          s"no-auth-route-interpreter\tweb.OpenRoutes\t$why"))
      rules.controllers shouldBe Some(("web.Controller", "web.Routes", "web.OpenRoutes"))
      MeasureRules.parse(Nil).controllers shouldBe None
    }
  }
}
