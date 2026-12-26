package ratchets.quality

import org.scalatest.flatspec.AnyFlatSpec
import org.scalatest.matchers.should.Matchers
import scala.meta.*
import scala.meta.transversers.XtensionCollectionLikeUI

/** The dispatch heads of a method body (ThinDispatch.of / operators), read from source text. */
class ThinDispatchTest extends AnyFlatSpec with Matchers {

  private given CanEqual[ThinDispatch.Head, ThinDispatch.Head] = CanEqual.derived

  private def body(statements: String): Tree = {
    val source = MethodMeasures
      .parse("O.scala", s"object O {\n  def f(a: A, s: S): Any = {\n$statements\n  }\n}")
      .toOption
      .get
    source.collect { case d: Defn.Def => d.body }.head
  }

  private def heads(statements: String, enumFields: Set[String] = Set.empty): Seq[ThinDispatch.Head] =
    ThinDispatch.of(Set("a"), body(statements), enumFields)

  private def calls(statements: String): Seq[Option[String]] = heads(statements).map(_.call)

  private def straight(statements: String): Seq[Boolean] = heads(statements).map(_.straight)

  "a match on a parameter" should "be a head when its cases name the user's own types, bare or qualified" in {
    calls("a match { case Changed(r) => r; case Unchanged => 0 }") shouldBe Seq(None)
    calls("a match { case Status.Success(r) => r; case Status.Failure(e) => e }") shouldBe Seq(None)
  }

  it should "be none when its cases are the library's, bare or qualified by the standard path" in {
    calls("a match { case Some(r) => r; case None => 0 }") shouldBe Nil
    calls("a match { case scala.util.Success(r) => r; case scala.util.Failure(e) => e }") shouldBe Nil
    calls("a match { case util.Success(r) => r; case _root_.scala.util.Failure(e) => e }") shouldBe Nil
    calls("a match { case scala.None => 0; case scala.Some(r) => r }") shouldBe Nil
  }

  it should "read a name qualified by a path that is not the standard library's as the user's" in {
    calls("a match { case my.util.Success(r) => r; case my.util.Failure(e) => e }") shouldBe Seq(None)
  }

  it should "see a user's type through a binding, an alternative, a type argument or a wrapping Right" in {
    calls("a match { case x @ Changed(r) => r; case _ => 0 }") shouldBe Seq(None)
    calls("a match { case Changed(r) | Moved(r) => r; case _ => 0 }") shouldBe Seq(None)
    calls("a match { case Right(Done(r)) => r; case Left(e) => e }") shouldBe Seq(None)
    calls("a match { case Right(Some(r)) => r; case Left(e) => e }") shouldBe Nil
    calls("a match { case Mode.Fast => 1; case Mode.Slow => 2 }") shouldBe Seq(None)
    calls("a match { case Mode.Fast | Mode.Slow => 1; case _ => 2 }") shouldBe Seq(None)
  }

  it should "be a head on a plain member of the parameter, named by the member" in {
    calls("a.trigger match { case Changed(r) => r; case _ => 0 }") shouldBe Seq(Some("trigger"))
    calls("a.pass.trigger match { case Changed(r) => r; case _ => 0 }") shouldBe Seq(Some("trigger"))
    calls("s.trigger match { case Changed(r) => r; case _ => 0 }") shouldBe Nil
  }

  it should "not be a head on a member of something that is no plain path of a parameter" in {
    calls("this.trigger match { case Changed(r) => r; case _ => 0 }") shouldBe Nil
  }

  "an enum field" should "make a match on it a head unless a local val hides it" in {
    heads("pacing match { case Pacing.Fast => 1; case _ => 2 }", Set("pacing")).map(_.call) shouldBe Seq(None)
    heads("val pacing = 3\n pacing match { case Pacing.Fast => 1; case _ => 2 }", Set("pacing")) shouldBe Nil
  }

  "a match or an if on a decided value" should "name the call and read straight arms" in {
    val found = heads("""val r = Refresh.decide(a, 1)
      |r match { case Changed(x) => repo.update(x); case _ => repo.skip() }""".stripMargin)
    found.map(_.call) shouldBe Seq(Some("decide"))
    found.map(_.straight) shouldBe Seq(true)
    heads("if (!Refresh.ready(a)) repo.skip() else repo.go()").map(h => (h.call, h.branches)) shouldBe
      Seq((Some("ready"), 1))
    heads("Refresh.decide(a).outcome match { case X => 1; case Y => 2 }").map(_.call) shouldBe Seq(Some("decide"))
  }

  it should "be none when the receiver is not a plain path, or the chain is too deep" in {
    heads("f().g(a) match { case X => 1; case Y => 2 }") shouldBe Nil
    heads("""val v1 = g(a)
      |val v2 = v1
      |val v3 = v2
      |val v4 = v3
      |val v5 = v4
      |val v6 = v5
      |val v7 = v6
      |v7 match { case X => 1; case Y => 2 }""".stripMargin) shouldBe Nil
  }

  it should "take an atomic swap of a single call as the call itself" in {
    calls("if (state.modify(_.admit(id))) a.x() else a.y()") shouldBe Seq(Some("admit"))
    calls("if (state.updateAndGet(s => s.admit(id))) a.x() else a.y()") shouldBe Seq(Some("admit"))
    calls("if (state.getAndUpdate(_.admit(id)).ok) a.x() else a.y()") shouldBe Seq(Some("admit"))
  }

  it should "read a swap with any other function as a plain call of the swap's own name" in {
    calls("if (state.modify(s => s.admit(id) + 1)) a.x() else a.y()") shouldBe Seq(Some("modify"))
    calls("if (state.modify(s => other.admit(id))) a.x() else a.y()") shouldBe Seq(Some("admit"))
    calls("if (state.modify(s => other().admit(id))) a.x() else a.y()") shouldBe Seq(Some("modify"))
    calls("if (state.modify(x => x)) a.x() else a.y()") shouldBe Seq(Some("modify"))
    calls("if (state.modify(_.admit(id), 2)) a.x() else a.y()") shouldBe Seq(Some("modify"))
    calls("if (f().modify(_.admit(id))) a.x() else a.y()") shouldBe Nil
    calls("if (state.modify(admit)) a.x() else a.y()") shouldBe Seq(Some("modify"))
  }

  it should "find the callee through type applications and curried calls" in {
    calls("if (check[Int](a)) a.x() else a.y()") shouldBe Seq(Some("check"))
    calls("if (check(a)(b)) a.x() else a.y()") shouldBe Seq(Some("check"))
    calls("if (this.check(a)) a.x() else a.y()") shouldBe Seq(Some("check"))
  }

  "an arm" should "be straight when it holds values, and not when it computes" in {
    straight("if (ok(a)) x.log(1) else y") shouldBe Seq(true)
    straight("if (ok(a)) { val v = x.g(1); v } else y") shouldBe Seq(true)
    straight("if (ok(a)) 1 + 2 else y") shouldBe Seq(false)
    straight("if (ok(a)) { val (p, q) = x.g(1); p } else y") shouldBe Seq(false)
  }

  it should "count an ascription, a new, an assignment, a tuple, a throw and a return as values over values" in {
    straight("if (ok(a)) (x: Int) else y") shouldBe Seq(true)
    straight("if (ok(a)) new Foo(x, y) else y") shouldBe Seq(true)
    straight("if (ok(a)) new Foo(x + 1) else y") shouldBe Seq(false)
    straight("if (ok(a)) { v = x; v } else y") shouldBe Seq(true)
    straight("if (ok(a)) (x, y) else y") shouldBe Seq(true)
    straight("if (ok(a)) throw new Boom(x) else y") shouldBe Seq(true)
    straight("if (ok(a)) return x else y") shouldBe Seq(true)
  }

  it should "count an interpolation of values as a value, but not one holding a lambda, and no head at all when it decides" in {
    straight("""if (ok(a)) log(s"got $x") else y""") shouldBe Seq(true)
    straight("""if (ok(a)) log(s"got ${xs.map(_ + 1)}") else y""") shouldBe Seq(false)
    straight("""if (ok(a)) log(s"got ${if (c) 1 else 2}") else y""") shouldBe Nil
  }

  it should "count a lambda that only selects a member as a value" in {
    straight("if (ok(a)) xs.map(_.network) else y") shouldBe Seq(true)
    straight("if (ok(a)) xs.map(w => w.address) else y") shouldBe Seq(true)
    straight("if (ok(a)) xs.map(w => v.address) else y") shouldBe Seq(false)
    straight("if (ok(a)) xs.map(_.network.id) else y") shouldBe Seq(true)
    straight("if (ok(a)) xs.map(_.run()) else y") shouldBe Seq(false)
    straight("if (ok(a)) xs.map((w, v) => w.a) else y") shouldBe Seq(false)
    straight("if (ok(a)) xs.map(w => w.a.b) else y") shouldBe Seq(true)
    straight("if (ok(a)) xs.map(w => 3.a) else y") shouldBe Seq(false)
  }

  "operators" should "read a chain of operands over values as one head" in {
    val chain = ThinDispatch.operators(body("xs.filter(x => x.a && !x.b || other)"))
    chain.map(h => (h.call, h.branches, h.straight)) shouldBe Seq((Some("&&"), 2, true))
    ThinDispatch.operators(body("xs.filter(x => x.a && f(x) + 1)")) shouldBe Nil
    ThinDispatch.operators(body("for (x <- xs) yield x.a || x.b")).map(_.branches) shouldBe Seq(1)
    ThinDispatch.operators(body("xs.filter(_.a && other)")).map(_.call) shouldBe Seq(Some("&&"))
  }
  "the user's types beside a wrapping Either" should "be seen through a bare name, a path, an alternative, a binding or `this`" in {
    calls("a match { case Right(v) => v; case Failed => 0 }") shouldBe Seq(None)
    calls("a match { case Right(v) => v; case Mode.Fast => 0 }") shouldBe Seq(None)
    calls("a match { case Right(v) | Left(v) => v; case Failed => 0 }") shouldBe Seq(None)
    calls("a match { case Failed => 0; case Right(v) => v }") shouldBe Seq(None)
    calls("a match { case Right(v) => v; case Left(e) | Mode.Slow => 0 }") shouldBe Seq(None)
    calls("a match { case Some[Int](v) => v; case None => 0 }") shouldBe Nil
    calls("a match { case Right(v) => v; case x @ Failed => 0 }") shouldBe Seq(None)
    calls("a match { case Right(v) => v; case Left(e) => e }") shouldBe Nil
    calls("a match { case this.Success(v) => v; case this.Failure(e) => e }") shouldBe Seq(None)
  }

  "the enum fields" should "default to none" in {
    ThinDispatch.of(Set("a"), body("a match { case Changed(r) => r; case _ => 0 }")).map(_.call) shouldBe Seq(None)
    ThinDispatch.of(Set.empty, body("pacing match { case Pacing.Fast => 1; case _ => 2 }")) shouldBe Nil
  }

  "an atomic swap" should "need a carried call: a method of the lambda's parameter or of a plain path" in {
    calls("if (state.modify(x => admit(x))) a.x() else a.y()") shouldBe Seq(Some("modify"))
    calls("if (state.modify(_.admit(id)(other))) a.x() else a.y()") shouldBe Seq(Some("modify"))
    calls("a.foo().x match { case Changed(r) => r; case Unchanged => 0 }") shouldBe Seq(Some("foo"))
  }
}
