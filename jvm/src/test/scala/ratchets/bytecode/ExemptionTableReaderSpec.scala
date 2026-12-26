package ratchets.bytecode

import org.scalatest.matchers.should.Matchers
import org.scalatest.wordspec.AnyWordSpec

class ExemptionTableReaderSpec extends AnyWordSpec with Matchers {

  private def refused(row: String): String =
    intercept[IllegalArgumentException](Exemptions.parse(Seq(row))).getMessage

  "a row" should {
    "be refused with its line number when it names no pattern" in {
      refused("datafanout\t\texempt\tcore\twhy") shouldBe "coupling-exemptions.tsv line 1: no pattern"
    }

    "be refused when a contract row names no contract" in {
      refused("contract\tapp.*\t\tcore\twhy") shouldBe "coupling-exemptions.tsv line 1: a contract row names its contract"
    }
  }
}
