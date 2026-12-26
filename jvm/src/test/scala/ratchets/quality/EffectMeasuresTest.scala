package ratchets.quality

import java.nio.file.Files

import org.scalatest.matchers.should.Matchers
import org.scalatest.wordspec.AnyWordSpec

class EffectMeasuresTest extends AnyWordSpec with Matchers {

  "an effect-sites file with no site" should {
    "fail the measure, naming the file (the build read nothing)" in {
      val root = Files.createTempDirectory("effect-measures")
      val effects = Files.write(root.resolve("sites.tsv"), Array.emptyByteArray)
      val failure = intercept[IllegalStateException](
        EffectMeasures.of(root, Nil, Map.empty, effects, root.resolve("touches.tsv")))
      failure.getMessage shouldBe s"quality: $effects holds no effect site"
    }
  }
}
