package ratchets.bytecode

import org.scalatest.matchers.should.Matchers
import org.scalatest.wordspec.AnyWordSpec

/** The rows of a layer table that are refused, each with the line it is on (LayerTableReader, through Layers.parse). */
class LayerTableReaderSpec extends AnyWordSpec with Matchers {

  private def refusal(lines: String*): String =
    intercept[IllegalArgumentException](Layers.parse(lines)).getMessage

  "a layer table made by hand" should {
    "have no ranks, no root package and no infrastructure unless it is given them" in {
      val table = Layers(Seq("a" -> 1, "a.b" -> 2), Set("a" -> "c"))
      (table.layerOf("a.b.d"), table.layerOf("a.x"), table.layerOf("z")) shouldBe ((Some(2), Some(1), None))
      (table.rankOf("a"), table.ordered(1), table.units, table.rootPackage, table.infrastructure) shouldBe
        ((None, false, Set.empty[String], "", Set.empty[String]))
    }
  }

  "a layer table" should {
    "refuse an allowed edge that is not <from>-><to>, with its line" in {
      refusal("layer\t1\ta\tbase", "allow\ta.x\twhy") shouldBe
        "coupling-layers.tsv line 2: `a.x` is not <from>-><to>"
      refusal("allow\t->b\twhy") should include("is not <from>-><to>")
      refusal("allow\ta->\twhy") should include("is not <from>-><to>")
      refusal("allow\ta->b->c\twhy") should include("is not <from>-><to>")
    }

    "refuse an infrastructure row naming no package or giving no why" in {
      refusal("# comment", "infrastructure\t\twhy") shouldBe
        "coupling-layers.tsv line 2: an infrastructure row names no package"
      refusal("infrastructure\tcommon\t ") should include("the infrastructure package common has no why")
    }

    "refuse a row of another shape, a layer that is no number, a rank twice or without a why or a layer" in {
      refusal("layer\t1\ta") should include("line 1: not a `layer`")
      refusal("layer\tone\ta\twhy") should include("layer `one` is not a number")
      refusal("layer\t1\ta\twhy", "rank\tx\ta\twhy") should include("rank `x` is not a number")
      refusal("layer\t1\ta\twhy", "rank\t0\ta\t ") should include("the rank of a has no why")
      refusal("layer\t1\ta\twhy", "rank\t0\ta\twhy", "rank\t1\ta\twhy") should include("a is ranked twice")
      refusal("rank\t0\tb\twhy") should include("b is ranked but no `layer` row places it")
      refusal("allow\ta->b\t ") should include("the allowed edge a->b has no why")
    }

    "read the rows, skipping blank lines and comments" in {
      val table = Layers.parse(Seq("", "# a comment", "layer\t1\ta\tbase", "infrastructure\tcommon\tshared", "allow\ta->b\tbridge"))
      table.layerOf("a") shouldBe Some(1)
      table.infrastructure shouldBe Set("common")
      table.allowed shouldBe Set(("a", "b"))
    }
  }
}
