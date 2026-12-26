package ratchets.quality

import java.nio.charset.StandardCharsets
import java.nio.file.Files

import org.scalatest.matchers.should.Matchers
import ratchets.LibraryTree
import org.scalatest.wordspec.AnyWordSpec

/** The check against the compiler: ValueClassShapes holds each shape as code that runs. The crashing ones must throw
  * ClassCastException (else the premise is gone and the check should be dropped), the working ones must not, and the
  * check must flag exactly the source lines the fixture marks `// crash`. The rest are text cases for what the fixture
  * cannot hold: a name that is no function value, shadowing, a field that is no value class's.
  */
class ValueClassLambdasTest extends AnyWordSpec with Matchers {

  private val ShowId: java.util.UUID => String = _.toString
  private val Add: (BigDecimal, BigDecimal) => BigDecimal = _ + _

  private def hitsIn(source: String): Seq[Int] =
    ValueClassLambdas.of(Seq("Example.scala" -> source, "Declared.scala" -> Declared)).hits.map(_.line)

  /** One value class (field `value`) and one type alias of a function type, declared in another source. */
  private val Declared =
    """package a
      |case class Id(value: java.util.UUID) extends AnyVal
      |object Aliases { type Show = java.util.UUID => String }""".stripMargin

  private def fixture: String =
    new String(
      Files.readAllBytes(LibraryTree.file("jvm/src/test/scala/ratchets/quality/ValueClassShapes.scala")),
      StandardCharsets.UTF_8)

  "the crashing shapes" should {
    "each throw ClassCastException on the compiler that builds core" in {
      val shapes = ValueClassShapes.crashing(ShowId, Add, ShowId)
      shapes.size should be > 10
      shapes.foreach((name, run) => withClue(name)(a[ClassCastException] should be thrownBy run()))
    }
  }

  "the working shapes" should {
    "each run" in {
      val shapes = ValueClassShapes.working(ShowId, Add)
      shapes.size should be > 10
      shapes.foreach((name, run) => withClue(name)(noException should be thrownBy run()))
    }
  }

  "the check over the fixture" should {
    "flag exactly the lines it marks `// crash`" in {
      val text = fixture
      val marked = text.linesIterator.zipWithIndex.collect {
        case (line, i) if line.endsWith("// crash") => i + 1
      }.toSeq
      marked.size should be > 10
      ValueClassLambdas.of(Seq("ValueClassShapes.scala" -> text)).hits.map(_.line) shouldBe marked
    }
  }

  "a lambda of the shape" should {
    "be a hit for a parameter, a local val, an alias, apply, a typed parameter, a for and braces" in {
      val source =
        """package a
          |object X {
          |  def p(ids: List[Id], f: java.util.UUID => String) = ids.map(id => f(id.value))
          |  def q(ids: List[Id]) = { val g = (u: java.util.UUID) => u.toString; ids.map(id => g.apply(id.value)) }
          |  def r(ids: List[Id], h: Show) = ids.foreach((id: Id) => h(id.value))
          |  def s(ids: List[Id], f: Function1[java.util.UUID, String]) = for (id <- ids; if true) yield f(id.value)
          |  def t(ids: List[Id], f: (java.util.UUID, java.util.UUID) => String) = ids.lazyZip(ids).map((a, b) => f(a.value, b.value))
          |  def u(ids: List[Id], f: java.util.UUID => String) = ids.map(id => { f(id.value) })
          |  def v(ids: List[Id], f: java.util.UUID => String) = ids.map { id => f(id.value) }
          |  def w(ids: List[Id], f: java.util.UUID => String) = for (id <- ids) yield { f(id.value) }
          |  def x(ids: List[Id]) = { val g = { (u: java.util.UUID) => u.toString }; ids.map(id => g(id.value)) }
          |}""".stripMargin
      hitsIn(source) shouldBe Seq(3, 4, 5, 6, 7, 8, 9, 10, 11)
    }

    "be no hit for a method, a member, a map, a shadowing name or a field that is no value class's" in {
      val source =
        """package a
          |class X(val member: java.util.UUID => String, plain: Map[Id, String]) {
          |  val local: java.util.UUID => String = _.toString
          |  def method(u: java.util.UUID): String = u.toString
          |  def a(ids: List[Id]) = ids.map(id => method(id.value))
          |  def b(ids: List[Id]) = ids.map(id => member(id.value))
          |  def c(ids: List[Id]) = ids.map(id => local(id.value))
          |  def d(ids: List[Id], m: Map[Id, String]) = ids.map(id => m(id))
          |  def e(ids: List[Id], f: java.util.UUID => String) = ids.map(f => f(f.value))
          |  def g(ids: List[Id], f: java.util.UUID => String) = ids.map { f => f(f.value) }
          |  def h(rows: List[Row], f: String => String) = rows.map(row => f(row.name))
          |  def i(ids: List[Id], f: java.util.UUID => String) = ids.map { case Id(v) => f(v) }
          |  def k(ids: List[Id], f: java.util.UUID => String) = ids.map(id => f(id.value).length)
          |  def l(ids: List[Id], f: (java.util.UUID, Int) => String) = ids.map(id => f(id.value, 1))
          |  def m(ids: List[Id], f: java.util.UUID => String => String) = ids.map(id => f(id.value)("x"))
          |  def o(ids: List[Id], f: java.util.UUID => String) = for (id <- ids; v = id.value) yield f(v)
          |  def s(ids: List[Id], f: java.util.UUID => String) = for (id <- ids; v = 1) yield f(id.value)
          |  def p(ids: List[Id], f: java.util.UUID => String) = { def f(x: Id) = x.toString; ids.map(id => f(id.value)) }
          |  def q(ids: List[Id], f: (java.util.UUID, java.util.UUID) => String) = ids.lazyZip(ids).map((a, b) => f(b.value, a.value))
          |  def r(ids: List[Id], f: java.util.UUID => String) = ids.map(id => f(id.id))
          |}
          |case class Row(name: String)""".stripMargin
      hitsIn(source) shouldBe empty
    }

    "be a hit inside a class whose plain constructor parameter is the function, and none for a val one" in {
      val source =
        """package a
          |class A(g: java.util.UUID => String) { def go(ids: List[Id]) = ids.map(id => g(id.value)) }
          |class B(val g: java.util.UUID => String) { def go(ids: List[Id]) = ids.map(id => g(id.value)) }
          |class D(var g: java.util.UUID => String) { def go(ids: List[Id]) = ids.map(id => g(id.value)) }
          |case class C(g: java.util.UUID => String) { def go(ids: List[Id]) = ids.map(id => g(id.value)) }""".stripMargin
      hitsIn(source) shouldBe Seq(2)
    }

    "read a function type through an alias of an alias" in {
      val source =
        """package a
          |object Z { type Mid = java.util.UUID => String; type Top = Mid }
          |object Y { def p(ids: List[Id], f: Z.Top) = ids.map(id => f(id.value)) }""".stripMargin
      // `Z.Top` is a qualified name: the check reads simple names only, which this case pins as not seen
      hitsIn(source) shouldBe empty
      val simple =
        """package a
          |object Z { type Mid = java.util.UUID => String; type Top = Mid
          |  def p(ids: List[Id], f: Top) = ids.map(id => f(id.value)) }""".stripMargin
      hitsIn(simple) shouldBe Seq(3)
    }
  }

  "the rows" should {
    "count the sources and value classes read, and name each hit by path and line, a line's hits summed" in {
      val result = ValueClassLambdas.of(
        Seq(
          "Declared.scala" -> Declared,
          "X.scala" ->
            """package a
              |object X { def p(ids: List[Id], f: java.util.UUID => String) = (ids.map(id => f(id.value)), ids.map(id => f(id.value))) }""".stripMargin
        ))
      QualityReport.valueClassRows(result) shouldBe Seq(
        "scanned\tvalue-class-sources\t2",
        "scanned\tvalue-classes\t1",
        "limit\tvalue-class-lambda\t0",
        "value-class-lambda\tX.scala:2\t2"
      )
    }

    "fail a source scalameta cannot parse, naming it" in {
      val error = intercept[IllegalStateException](ValueClassLambdas.of(Seq("Broken.scala" -> "object {")))
      error.getMessage should include("Broken.scala")
    }
  }
}
