package ratchets.quality

import ratchets.TestRules
import scala.meta.*

import org.scalatest.matchers.should.Matchers
import org.scalatest.wordspec.AnyWordSpec

/** The safety measures, one shape each that counts and its twin that does not (the owner, 2026-12-09, 2026-12-10). */
class SafetyTest extends AnyWordSpec with Matchers {

  private def tree(source: String): Source = MethodMeasures.parse("Example.scala", source).fold(fail(_), identity)

  private def method(source: String, name: String): MethodMeasures.Method =
    MethodMeasures.methods(tree(source), TestRules.knowledge.sql).find(_.name == name).getOrElse(fail(s"no method $name"))

  private def swallowed(body: String): Seq[String] =
    method(s"object Example {\n  def f(): Any = {\n$body\n  }\n}", "f").swallowed.map(_.what)

  private def parameters(source: String): Seq[Int] = Safety.constructors(tree(source)).map(_.signature.parameters)
  private def booleans(source: String): Seq[Int] = Safety.constructors(tree(source)).map(_.signature.booleans.size)

  "a catch-all arm" should {
    "count when it drops the error" in {
      swallowed("try run() catch { case _: Exception => () }") shouldBe Seq("catch arm `_: Exception` drops the error")
      swallowed("try run() catch { case NonFatal(_) => None }") should have size 1
      swallowed("try run() catch { case e: Throwable => 0 }") should have size 1
      swallowed("future.recover { case _ => default }") shouldBe Seq(".recover arm `_` drops the error")
    }

    "not count when it logs, counts, rethrows, carries the error or names the failure" in {
      swallowed("try run() catch { case NonFatal(e) => logger.warn(\"lost\", e); None }") shouldBe empty
      swallowed("try run() catch { case _: Exception => failures.inc(); None }") shouldBe empty
      swallowed("try run() catch { case e: Throwable => cleanUp(); throw e }") shouldBe empty
      swallowed("try run() catch { case NonFatal(e) => Left(e.getMessage) }") shouldBe empty
      swallowed("try run() catch { case NonFatal(_) => Outcome.Failed }") shouldBe empty
      swallowed("future.recover { case e => Problem(e) }") shouldBe empty
    }

    "not count a narrow arm: the error it names is handled by policy" in {
      swallowed("try run() catch { case _: java.io.FileNotFoundException => None }") shouldBe empty
    }
  }

  "Try(...).toOption and Try(...).getOrElse" should {
    "count, a Try kept as a value should not" in {
      swallowed("Try(s.toInt).toOption") shouldBe Seq("Try(...).toOption")
      swallowed("scala.util.Try { read() }.getOrElse(0)") shouldBe Seq("Try(...).getOrElse")
      swallowed("Try(s.toInt).toEither") shouldBe empty
      swallowed("s.toIntOption") shouldBe empty
    }
  }

  "a Boolean parameter" should {
    "count on a public def and a class constructor, not on a private or override def" in {
      method("object Example { def f(force: Boolean, n: Int): Int = n }", "f").signature.booleans
        .map(_.what) shouldBe Seq("force: Boolean")
      method("object Example { private def f(force: Boolean): Int = 0 }", "f").signature.booleans shouldBe empty
      method("object Example { override def f(force: Boolean): Int = 0 }", "f").signature.booleans shouldBe empty
      method("object Example { def f(n: Int)(using strict: Boolean): Int = n }", "f").signature.booleans shouldBe empty
      booleans("class Worker(dryRun: Boolean) { def go = if (dryRun) 0 else 1 }") shouldBe Seq(1)
    }

    "not count a case class field never read inside its own class, but count one branched on there" in {
      booleans("final case class Row(id: Int, enabled: Boolean)") shouldBe Seq(0)
      booleans("final case class Row(id: Int, on: Boolean) { def lit = copy(on = true) }") shouldBe Seq(0)
      booleans("final case class Row(id: Int, enabled: Boolean) { def shown = if (enabled) id else 0 }") shouldBe Seq(1)
    }
  }

  "the parameters" should {
    "count every explicit one of a def and a constructor, a using clause aside" in {
      method(
        "object Example { def f(a: Int, b: Int)(c: Int)(using d: Int): Int = a }",
        "f").signature.parameters shouldBe 3
      parameters(
        "class C(a: Int, b: Int, c: Int, d: Int, e: Int, f: Int, g: Int) { def this() = this(1, 2, 3, 4, 5, 6, 7) }"
      ) shouldBe Seq(7, 0)
    }

    "leave a case-class record's fields out, the data-bag rule holding them, and count a class constructor's" in {
      val eight = "(a: Int, b: Int, c: Int, d: Int, e: Int, f: Int, g: Int, h: Int)"
      parameters(s"final case class Row$eight") shouldBe Seq(0)
      parameters(s"final class Row$eight") shouldBe Seq(8)
    }

    "leave out a constructor taking only dependencies, and count one that carries data" in {
      val dependencies =
        "(repo: Repo, service: Service, clock: ClockService, config: Config, send: Request => Response)"
      parameters(s"class Worker$dependencies { def go = 1 }") shouldBe Seq(0)
      parameters(s"class Worker$dependencies") shouldBe Seq(0)
      parameters("class Worker(repo: Repo, service: Service, limit: Int) { def go = 1 }") shouldBe Seq(3)
      parameters("class Worker(repo: Repo, name: Option[String]) { def go = 1 }") shouldBe Seq(2)
      parameters("class Worker(repo: Repo, clientIds: Seq[ClientId]) { def go = 1 }") shouldBe Seq(2)
      parameters("class Worker(repo: Repo, retry: Boolean) { def go = 1 }") shouldBe Seq(2)
      parameters("class Worker(repo: Repo, pair: (Asset, Asset)) { def go = 1 }") shouldBe Seq(2)
      parameters("class Worker(repo: Repo, attempts: Attempts = Attempts.Default) { def go = 1 }") shouldBe Seq(2)
    }

    "read the classes of a package object as members of it" in {
      parameters("package object util { class W(a: Int, b: Int) }") shouldBe Seq(2)
      Safety.constructors(tree("package object util { class W(a: Int) }")).map(_.owner) shouldBe Seq("util.W")
    }

    "leave out a secondary constructor taking only dependencies as well" in {
      parameters("class W(a: Int) { def this(repo: Repo) = this(1) }") shouldBe Seq(1, 0)
      parameters("class W(a: Int) { def this(repo: Repo, limit: Long) = this(1) }") shouldBe Seq(1, 2)
    }
  }

  "the `collaborators` parameters rule" should {
    def collaboratorParameters(source: String, data: Set[String] = Set.empty): Seq[Int] = {
      val parsed = tree(source)
      Safety.constructors(parsed, Some(data ++ Safety.dataAliases(parsed, data))).map(_.signature.parameters)
    }
    val eight = "(a: Clock, b: Repo, c: Sink, d: Pool, e: Seq[Repo], f: Clock, g: Repo, h: Sink)"

    "leave out a constructor of collaborators only, and count all of one with a data parameter" in {
      collaboratorParameters(s"final class Wired$eight") shouldBe Seq(0)
      collaboratorParameters("final class Wired(a: Clock, b: Repo, c: Sink, d: Pool, e: Seq[Repo], f: Clock, g: Repo, name: String)") shouldBe Seq(8)
    }

    "read a type the collaborators table records as data, and an opaque alias of a value, as data" in {
      val withRecord = "final class W(a: Clock, b: Repo, c: Sink, d: Pool, e: Clock, f: Repo, country: Country)"
      collaboratorParameters(withRecord) shouldBe Seq(0)
      collaboratorParameters(withRecord, Set("Country")) shouldBe Seq(7)
      collaboratorParameters("object Ids { opaque type FilmId = String }\nfinal class W(a: Clock, b: Repo, film: FilmId)") shouldBe Seq(3)
    }

    "differ from the default, whose dependencies are told by syntax: an id-named parameter is data there only" in {
      parameters("class Worker(repo: Repo, clientIds: Seq[ClientId]) { def go = 1 }") shouldBe Seq(2)
      collaboratorParameters("class Worker(repo: Repo, clientIds: Seq[ClientId]) { def go = 1 }") shouldBe Seq(0)
    }
  }

  "the rows" should {
    "key a constructor `<Owner.Class>.this` and hold every kind to its limit" in {
      val source = QualityReport.SourceFile(
        "m/src/main/scala/C.scala",
        "object O {\n  class C(a: Int, b: Int, c: Int, d: Int, e: Int, f: Int, g: Int, on: Boolean) { def x = Try(a).toOption.get }\n}"
      )
      SafetyRows.rows(QualityReport.measureAll(Seq(source))) shouldBe Seq(
        "scanned\tconstructors\t1",
        "limit\tswallowed-error\t0",
        "limit\tpartial-call\t0",
        "limit\tboolean-parameter\t0",
        "limit\tparameters\t6",
        "boolean-parameter\tm/src/main/scala/C.scala:O.C.this\t1",
        "parameters\tm/src/main/scala/C.scala:O.C.this\t8",
        "partial-call\tm/src/main/scala/C.scala\t1",
        "swallowed-error\tm/src/main/scala/C.scala:O.C.x\t1"
      )
    }
  }
  "the catch-all shapes" should {
    "include a qualified throwable and a bound alternative, and read a caught error bound to a name as seen" in {
      swallowed("try run() catch { case _: java.lang.Throwable => 0 }") shouldBe
        Seq("catch arm `_: java.lang.Throwable` drops the error")
      swallowed("try run() catch { case e: java.lang.Throwable => Left(e) }") shouldBe empty
      swallowed("try run() catch { case t @ (_: Exception) => 0 }") shouldBe Seq("catch arm `t @ (_: Exception)` drops the error")
      swallowed("try run() catch { case t @ (_: Exception) => log(t) }") shouldBe empty
    }

    "read a type named for a failure as the failure being seen" in {
      swallowed("try run() catch { case _: Exception => (None: Option[PaymentFailure]) }") shouldBe empty
    }

    "read a recover's handler given as a block, a parenthesised function or a value" in {
      swallowed("future.recover({ case _ => default })") shouldBe Seq(".recover arm `_` drops the error")
      swallowed("future.recoverWith { case _ => other }") shouldBe Seq(".recoverWith arm `_` drops the error")
      swallowed("future.recover(handler)") shouldBe empty
      swallowed("future.recover({ { case _ => default } })") shouldBe Seq(".recover arm `_` drops the error")
    }
  }

  "the members of a package object" should {
    "be named after it" in {
      method("package object shapes { def f(force: Boolean): Int = 0 }", "f").owner shouldBe "shapes"
    }
  }

  "a Boolean parameter" should {
    "count when written qualified" in {
      method("object Example { def f(force: scala.Boolean): Int = 0 }", "f").signature.booleans.map(_.what) shouldBe
        Seq("force: Boolean")
    }
  }
}
