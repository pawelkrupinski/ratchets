package ratchets.quality

import org.scalatest.matchers.should.Matchers
import org.scalatest.wordspec.AnyWordSpec

/** Each counted shape beside its twin that must not count. */
class ImplicitUsesTest extends AnyWordSpec with Matchers {

  private def found(body: String, allowed: Set[String] = Set.empty): Seq[ImplicitUses.Found] =
    ImplicitUses.of(Seq("Example.scala" -> s"object Example {\n$body\n}"), allowed)

  private def written(body: String): Seq[String] = found(body).map(_.hit.written)

  private def forms(body: String): Seq[ImplicitUses.Form] = found(body).map(_.form)

  import ImplicitUses.Form.*

  "a using or implicit parameter clause" should {
    "count once on a def, a class, a trait, an enum case, an extension and a declaration" in {
      written("def f(x: Int)(using z: Zone) = x") shouldBe Seq("(using z: Zone)")
      written("def f(x: Int)(implicit z: Zone, w: Wire) = x") shouldBe Seq("(implicit z: Zone, w: Wire)")
      written("class C(x: Int)(using val z: Zone)") shouldBe Seq("(using val z: Zone)")
      written("class C()(implicit z: Zone)") shouldBe Seq("(implicit z: Zone)")
      written("trait T(using Zone)") shouldBe Seq("(using Zone)")
      written("enum E { case A()(using z: Zone) }") shouldBe Seq("(using z: Zone)")
      written("extension (x: Int)(using z: Zone) def g = x") shouldBe Seq("(using z: Zone)")
      written("extension (x: Int) def g(using z: Zone) = x") shouldBe Seq("(using z: Zone)")
      written("trait T { def f(using z: Zone): Int }") shouldBe Seq("(using z: Zone)")
      forms("def f(using z: Zone) = 1") shouldBe Seq(ParameterClause)
    }

    "count an anonymous clause, each of several clauses and a by-name one, on one line however written" in {
      written("def f(using Zone, Wire) = 1") shouldBe Seq("(using Zone, Wire)")
      written("def f(using a: Zone)(using b: Wire) = 1") shouldBe Seq("(using a: Zone)", "(using b: Wire)")
      written("def f(using z: => Zone) = 1") shouldBe Seq("(using z: => Zone)")
      written("def f(using\n    z: Zone,\n    w: Wire\n) = 1") shouldBe Seq("(using z: Zone, w: Wire)")
    }

    "count a given's clause, written with `using` or as the newer syntax writes it" in {
      written("given box(using z: Zone): Box = Box(z)") shouldBe Seq("(using z: Zone)")
      written("given (using z: Zone): Box = Box(z)") shouldBe Seq("(using z: Zone)")
      written("given [A] => (show: Show[A]) => Show[List[A]] = ???") shouldBe Seq("(show: Show[A])")
      written("given box(using z: Zone): Box with { def a = 1 }") shouldBe Seq("(using z: Zone)")
    }

    "leave a plain clause, a call's using argument, an extension, summon and derives alone" in {
      written("def f(z: Zone) = 1") shouldBe empty
      written("def f = g(1)(using zone)") shouldBe empty
      written("extension (x: Int) def g = x") shouldBe empty
      written("def f = summon[Zone]") shouldBe empty
      written("def f = implicitly[Zone]") shouldBe empty
      written("case class C(a: Int) derives Codec, CanEqual") shouldBe empty
      written("implicit val zone: Zone = Zone.utc") shouldBe empty
      written("given zone: Zone = Zone.utc") shouldBe empty
      written("def f(zone: Zone) = { import zone.given; val x: Zone = zone; x }") shouldBe empty
    }

    "leave a lambda's implicit binding alone: it is no clause of ours" in {
      written("def f = Action { implicit request: Req => ok }") shouldBe empty
      written("def f = db.run { implicit session => ok }") shouldBe empty
    }

    "leave a clause holding only allowed types, and count a mixed one once" in {
      Seq(
        "ExecutionContext", "scala.concurrent.ExecutionContext", "Position", "source.Position", "ClassTag[A]",
        "Materializer", "Request[A]", "RequestHeader", "Messages", "Quotes", "Type[A]", "CanEqual[A, A]",
        "Mirror.ProductOf[A]", "A =:= B", "A <:< B", "ValueOf[A]").foreach { allowed =>
        written(s"def f[A, B](using x: $allowed) = 1") shouldBe empty
      }
      written("def f(using ec: ExecutionContext, t: ClassTag[Int]) = 1") shouldBe empty
      written("def f(using ec: => ExecutionContext) = 1") shouldBe empty
      written("def f(using ec: ExecutionContext, z: Zone) = 1") should have size 1
    }

    "take a consumer's allowed types by their last name, type arguments ignored" in {
      val rows = Set("Trace", "Tag")
      found("def f[A](using t: zio.Trace, tag: Tag[A]) = 1", rows) shouldBe empty
      found("def f[A: Tag] = 1", rows) shouldBe empty
      found("def f(using t: Traced) = 1", rows) should have size 1
    }
  }

  "a type's last name" should {
    "be read through a projection, a dependent parameter and a refinement, and a function type has none" in {
      written("def f(using t: Tags#ClassTag[Int]) = 1") shouldBe empty
      written("type T = (r: Request[A]) ?=> r.Body") shouldBe empty
      written("def f(using r: Request[A] { type Body = B }) = 1") shouldBe empty
      written("def f(using g: Int => Int) = 1") should have size 1
      written("def f(using r: { def a: Int }) = 1") should have size 1
    }
  }

  "a context bound" should {
    "count one a bound, on defs, classes, extensions, enums and givens, however several are written" in {
      written("def f[A: Ordering](a: A) = 1") shouldBe Seq("A: Ordering")
      written("def f[A: Show: Eq] = 1") shouldBe Seq("A: Show", "A: Eq")
      written("def f[A: {Show, Eq}] = 1") shouldBe Seq("A: Show", "A: Eq")
      written("def f[A: Show as show] = 1") shouldBe Seq("A: Show")
      written("def f[F[_]: Monad] = 1") shouldBe Seq("F: Monad")
      written("class C[A: Show]") shouldBe Seq("A: Show")
      written("extension [A: Show](a: A) def g = a") shouldBe Seq("A: Show")
      written("enum E[A: Show] { case B extends E[Int] }") shouldBe Seq("A: Show")
      written("given [A: Show] => Show[List[A]] = ???") shouldBe Seq("A: Show")
      forms("def f[A: Show] = 1") shouldBe Seq(ContextBound)
    }

    "leave a bound of an allowed type, other bounds, ascriptions, type lambdas and match types alone" in {
      written("def f[A: ClassTag] = 1") shouldBe empty
      written("def f[A: reflect.ClassTag, B: Type](using Quotes) = 1") shouldBe empty
      written("def f[A <: Ordering[A], B >: Null] = 1") shouldBe empty
      written("def f(a: Any) = a match { case o: Ordering[?] => (o: Ordering[?]) }") shouldBe empty
      written("type L = [X] =>> Map[String, X]") shouldBe empty
      written("type M[X] = X match { case String => Char }") shouldBe empty
    }
  }

  "an Ordering given" should {
    "count however it is declared" in {
      Seq(
        "given Ordering[Box] = Ordering.by(_.a)",
        "given byA: Ordering[Box] = Ordering.by(_.a)",
        "given scala.math.Ordering[Box] = ???",
        "given Ordering[Box] with { def compare(a: Box, b: Box) = 0 }",
        "given Ordering[Box]:\n  def compare(a: Box, b: Box) = 0",
        "implicit val byA: Ordering[Box] = Ordering.by(_.a)",
        "implicit lazy val byA: Ordering[Box] = Ordering.by(_.a)",
        "implicit def byA: Ordering[Box] = ???",
        "implicit object ByA extends Ordering[Box] { def compare(a: Box, b: Box) = 0 }",
        "trait T { given byA: Ordering[Box] }").foreach(source => forms(source) shouldBe Seq(OrderingGiven))
    }

    "count its own using clause beside it" in {
      forms("given [A](using o: Ordering[A]): Ordering[Box[A]] = ???") should
        contain theSameElementsAs Seq(OrderingGiven, ParameterClause)
    }

    "leave an ordering that is a plain value, and a given of another type, alone" in {
      written("val byA: Ordering[Box] = Ordering.by(_.a)") shouldBe empty
      written("object ByA extends Ordering[Box] { def compare(a: Box, b: Box) = 0 }") shouldBe empty
      written("given Show[Ordering[Box]] = ???") shouldBe empty
      written("def f = boxes.sorted(using byA)") shouldBe empty
    }
  }

  "an implicit conversion" should {
    "count a Conversion given and an implicit def of one explicit parameter" in {
      forms("given Conversion[A, B] = B(_)") shouldBe Seq(Conversion)
      forms("given c: Conversion[A, B] with { def apply(a: A) = B(a) }") shouldBe Seq(Conversion)
      forms("implicit val c: Conversion[A, B] = B(_)") shouldBe Seq(Conversion)
      written("implicit def toB(a: A): B = B(a)") shouldBe Seq("implicit def toB")
      forms("implicit def toB(a: A)(implicit z: Zone): B = B(a)") should
        contain theSameElementsAs Seq(Conversion, ParameterClause)
    }

    "leave other defs alone" in {
      written("def toB(a: A): B = B(a)") shouldBe empty
      written("implicit def both(a: A, b: A): B = B(a)") shouldBe empty
      forms("implicit def b(implicit a: A): B = B(a)") shouldBe Seq(ParameterClause)
    }
  }

  "a context function" should {
    "count each `?=>` of a type and each context lambda" in {
      written("type Task = Zone ?=> Unit") shouldBe Seq("Zone ?=> Unit")
      written("def f(body: (Zone, Wire) ?=> Unit) = 1") shouldBe Seq("(Zone, Wire) ?=> Unit")
      written("type T = Zone ?=> Wire ?=> Unit") should have size 2
      written("def f = run { zone ?=>\n  use(zone)\n}") shouldBe Seq("zone ?=>")
      written("def f = run { (z: Zone) ?=> use(z) }") shouldBe Seq("(z: Zone) ?=>")
      forms("type Task = Zone ?=> Unit") shouldBe Seq(ContextFunction)
    }

    "leave a plain function, and one over allowed types alone" in {
      written("type Task = Zone => Unit") shouldBe empty
      written("def f = run { zone => use(zone) }") shouldBe empty
      written("type Task = ExecutionContext ?=> Unit") shouldBe empty
      written("def f = run { (q: Quotes) ?=> use(q) }") shouldBe empty
      written("val a = \"Zone ?=> Unit\" // (using z: Zone)") shouldBe empty
    }
  }

  "an implicit class" should {
    "count once" in {
      written("implicit class Rich(val x: Int) extends AnyVal { def g = x }") shouldBe Seq("implicit class Rich")
      forms("implicit class Rich(x: Int) { def g = x }") shouldBe Seq(ImplicitClass)
    }

    "leave a class and an extension alone" in {
      written("class Rich(val x: Int) { def g = x }") shouldBe empty
      written("extension (x: Int) def g = x") shouldBe empty
    }
  }

  "a CanEqual or JSON codec given" should {
    "not count in any form, its parameters and bounds included" in {
      written("given CanEqual[Box, Box] = CanEqual.derived") shouldBe empty
      written("given [A, B](using CanEqual[A, B]): CanEqual[Box[A], Box[B]] = CanEqual.derived") shouldBe empty
      written("given [A: Show] => CanEqual[Box[A], Box[A]] = CanEqual.derived") shouldBe empty
      Seq("Format", "OFormat", "Reads", "Writes", "OWrites", "Encoder", "Decoder", "Codec").foreach { codec =>
        written(s"given $codec[Box] = ???") shouldBe empty
        written(s"given [A](using f: Format[A]): $codec[Box[A]] = ???") shouldBe empty
        written(s"implicit def box[A: Format]: $codec[Box[A]] = ???") shouldBe empty
        written(s"implicit def box[A](implicit f: Format[A]): $codec[Box[A]] = ???") shouldBe empty
        written(s"given [A: Format] => $codec[Box[A]] with { def a = 1 }") shouldBe empty
      }
    }

    "not count where a def takes the codec, as a bound or the clause it stands for" in {
      written("def send[A: Writes](a: A) = 1") shouldBe empty
      written("def send[A: {Encoder, Decoder}](a: A) = 1") shouldBe empty
      written("def send[A](a: A)(using w: Writes[A]) = 1") shouldBe empty
    }

    "still count what stands beside it" in {
      written("def send[A: Writes: Ordering](a: A) = 1") should have size 1
      written("def send[A](a: A)(using w: Writes[A], sender: Sender) = 1") should have size 1
    }
  }

  "implicit-use" should {
    "say where each is, with the remedy of its form, and write the rows" in {
      val hits = ImplicitUses.of(
        Seq(
          "b/src/test/scala/B.scala" -> "object B {\n  def f[A: Show](using z: Zone) = 1\n}",
          "A.scala" -> "object A"),
        Set.empty)
      SourceHits.flooredRows(ImplicitUses.Kind, 2, hits.map(_.hit)) shouldBe Seq(
        "scanned\timplicit-use-sources\t2",
        "limit\timplicit-use\t0",
        "implicit-use\tb/src/test/scala/B.scala\t2")
      val explained = ImplicitUses.explained(hits)
      explained.head should (include("B.scala:2") and include("A: Show") and include("order: Ordering[A]"))
      explained.last should include("ordinary parameter")
    }

    "name a remedy for every form" in {
      val every = found(
        "given Ordering[A] = ???; given Conversion[A, B] = ???; type T = Zone ?=> Unit; implicit class C(a: A)")
      every.map(_.form) shouldBe Seq(OrderingGiven, Conversion, ContextFunction, ImplicitClass)
      ImplicitUses.explained(every).zip(Seq("name it at the sort", "by name", "a plain function", "`extension`")).foreach {
        (line, remedy) => line should include(remedy)
      }
    }
  }

  private def reported(measureRules: String): Seq[String] = ReportedRows.of(
    "implicit-use", measureRules, "object A { def f(using z: Zone, t: Trace) = 1; def g(using t: Trace) = 1 }\n")

  "the quality report" should {
    "write no implicit-use row for a consumer that did not ask" in {
      reported("") shouldBe empty
    }

    "write them, test sources included and its allowed types left out, for one that opted in" in {
      reported(
        "opt-in\timplicit-use\timplicit parameters are held in this repository\n" +
          "implicit-allowed\tTrace\ta tracing library demands it of every effect\n") shouldBe Seq(
        "scanned\timplicit-use-sources\t2",
        "limit\timplicit-use\t0",
        "implicit-use\tapp/src/test/scala/A.scala\t1")
    }
  }
}
