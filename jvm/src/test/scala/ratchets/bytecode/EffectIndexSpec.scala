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

  private def methodOf(owner: String, name: String): ClassReferences.Method = index.methods(owner)(name).head

  "the methods a call may run" should {
    "be the nearest ancestors' declaration when the classes between declare none" in {
      index.targets(s"$fixture.Low#n") shouldBe Seq(s"$fixture.Base#n")
    }
  }

  "the overload a call runs" should {
    val strings = s"$fixture.Strings"

    "be the method of the call's descriptor when the class declares two or more of the name" in {
      index.overload(strings, "put", Set("(Ljava/lang/String;)I")).map(_.descriptor) shouldBe Seq("(Ljava/lang/String;)I")
      index.overload(strings, "put", Set("(I)I")).map(_.descriptor) shouldBe Seq("(I)I")
    }

    "be the methods of the bridge's arity, for the descriptor of the erased bridge a generic override takes" in {
      index.overload(strings, "put", Set("(Ljava/lang/Object;)I")).map(_.descriptor).toSet shouldBe
        Set("(Ljava/lang/String;)I", "(I)I")
    }

    "be none for a name with one method" in {
      index.overload(s"$fixture.Base", "n", Set("()I")) shouldBe Nil
    }
  }

  "the lambdas a lazy val's initializer hands to production code" should {
    "be kept by the object: a class's own `$lzyINIT`, and a trait's getter that a subtype's `$lzyINIT` runs" in {
      val own = s"$fixture.LazyOwn"
      index.keptLambdas(own, methodOf(own, "held$lzyINIT2")) shouldBe Set("held$lzyINIT2$$anonfun$1")
      val holder = s"$fixture.LazyHolder"
      index.keptLambdas(holder, methodOf(holder, "held")) shouldBe Set("held$$anonfun$1")
    }

    "be kept when handed to a production method, with the lambdas nested in them, out of the initializer's own code" in {
      val own = s"$fixture.LazyOwn"
      val initializer = index.methods(own).keys.find(_.startsWith("kept$lzyINIT")).get
      index.keptLambdas(own, methodOf(own, initializer)) shouldBe Set(s"$initializer$$$$anonfun$$1")
      index.lifted(own, methodOf(own, initializer)) shouldBe Nil
    }

    "be none for a method that is no initializer" in {
      val own = s"$fixture.LazyOwn"
      index.keptLambdas(own, methodOf(own, "held")) shouldBe empty
    }

    "be left out of the initializer's own code, with the lambdas nested in them" in {
      val own = s"$fixture.LazyOwn"
      index.lifted(own, methodOf(own, "held$lzyINIT2")) shouldBe Nil
    }
  }

  "the bare lambdas of a method's local vals" should {
    val shapes = s"$fixture.Shapes$$"
    val built = new EffectIndex(
      Seq(MixedEffects.Source("jvm/src/test/scala/ratchets/bytecode/indexfixture/Lambdas.scala", CouplingFixtures.compiled(fixture))),
      MixedEffects.Rules(adapters = Nil, roots = Nil, knowledge = TestRules.knowledge, siteRules = Set(MixedEffects.SiteRule.BuiltLambdas))
    )

    "be the method's own code, with the lambdas nested in them, and the bridges standing for them" in {
      built.lifted(shapes, methodOf(shapes, "local")).toSet shouldBe
        Set("$anonfun$2", "$anonfun$3", "$anonfun$3$$anonfun$1", "$anonfun$adapted$1", "$anonfun$adapted$2").map(l => s"$shapes#$l")
    }

    "include the bare lambda a lifted lambda builds, when it is on the method's lines" in {
      built.lifted(shapes, methodOf(shapes, "nestedLocal")).toSet shouldBe
        Set("$anonfun$4", "nestedLocal$$anonfun$1").map(l => s"$shapes#$l")
    }
  }

  "the methods that build a lambda" should {
    "be followed through the lambdas that build it, to the methods" in {
      val direct = Map("$anonfun$2" -> Set("$anonfun$1"), "$anonfun$1" -> Set("run$$anonfun$1", "plain"))
      index.builderRoots(direct, "$anonfun$2", Set("$anonfun$2")) shouldBe Set("run", "plain")
    }

    "stop at a builder already followed, so a cycle ends" in {
      val cycle = Map("$anonfun$1" -> Set("$anonfun$2"), "$anonfun$2" -> Set("$anonfun$1", "m"))
      index.builderRoots(cycle, "$anonfun$1", Set("$anonfun$1")) shouldBe Set("m")
    }

    "be none for a lambda no method names" in {
      index.builderRoots(Map("$anonfun$1" -> Set("$anonfun$9")), "$anonfun$1", Set("$anonfun$1")) shouldBe empty
    }
  }
}
