package ratchets.bytecode

import org.scalatest.matchers.should.Matchers
import org.scalatest.wordspec.AnyWordSpec
import ratchets.TestRules

/** Which production methods a call may run, and which are a task's bodies, over the class files of ratchets.bytecode.indexfixture. */
class EffectIndexSpec extends AnyWordSpec with Matchers {

  private val fixture = "ratchets.bytecode.indexfixture"
  private val index = new EffectIndex(
    Seq(MixedEffects.Source("jvm/src/test/scala/ratchets/bytecode/indexfixture/Hierarchy.scala", CouplingFixtures.compiled(fixture))),
    MixedEffects.Rules(adapters = Nil, roots = Nil, knowledge = TestRules.knowledge))

  "the methods a call may run" should {
    "be the declaration a type inherits from the nearest ancestor that has one, and every override below the receiver" in {
      index.targets(s"$fixture.Mid#m()").toSet shouldBe Set(s"$fixture.Top#m", s"$fixture.Leaf#m", s"$fixture.Sub#m")
      index.targets(s"$fixture.Sub#m").toSet shouldBe Set(s"$fixture.Sub#m")
    }

    "be the one class that declares a constructor or a private method" in {
      index.targets(s"$fixture.Sub#<init>") shouldBe Seq(s"$fixture.Sub#<init>")
      index.targets(s"$fixture.Leaf#hidden") shouldBe Seq(s"$fixture.Leaf#hidden")
    }

    "be none for a constructor the class lacks, an unknown type, a method no ancestor declares or a call without an owner" in {
      index.targets(s"$fixture.Sub#<clinit>") shouldBe Nil
      index.targets("a.Elsewhere#m") shouldBe Nil
      index.targets(s"$fixture.Unrelated#m") shouldBe Nil
      index.targets("m") shouldBe Nil
    }
  }

  "the task bodies" should {
    "hold the `call` of a class implementing Callable" in {
      index.taskBodies should contain(s"$fixture.Job#call")
    }
  }
}
