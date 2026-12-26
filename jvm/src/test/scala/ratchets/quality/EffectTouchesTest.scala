package ratchets.quality

import org.scalatest.matchers.should.Matchers
import org.scalatest.wordspec.AnyWordSpec

/** The effect touches' explanation: one line each, in path and line order. */
class EffectTouchesTest extends AnyWordSpec with Matchers {

  "the explanation" should {
    "list the touches by path, then line, each with its kind and call" in {
      val touches = EffectTouches.parse(
        Seq(
          "b/B.scala\t3\tclock\tjava.time.Clock#instant",
          "a/A.scala\t9\tfile\tjava.nio.file.Files#read",
          "a/A.scala\t2\tclock\tjava.time.Clock#instant"))
      EffectTouches.explained(touches).map(_.split('\t').toSeq.slice(1, 4)) shouldBe
        Seq(
          Seq("a/A.scala", "touch", "a/A.scala:2"),
          Seq("a/A.scala", "touch", "a/A.scala:9"),
          Seq("b/B.scala", "touch", "b/B.scala:3"))
    }
  }
}
