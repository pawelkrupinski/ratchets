package ratchets.quality

import org.scalatest.matchers.should.Matchers
import org.scalatest.wordspec.AnyWordSpec

import java.nio.charset.StandardCharsets
import java.nio.file.Files

/** The Scala front end of the concept measure: the shapes two copies of one concept share and two concepts do not, rewritten
  * with neutral names from pairs found while calibrating. The grouping itself is the Python gate's (test_concept_scala.py
  * reads a units file this reader writes). */
class ConceptUnitsTest extends AnyWordSpec with Matchers {

  private def units(text: String): Seq[ConceptUnits.ConceptUnit] =
    ConceptUnits.unitsOf("lib/Shelf.scala", text).fold(fail(_), identity)

  private def unit(text: String, name: String): ConceptUnits.ConceptUnit =
    units(text).find(_.name == name).getOrElse(fail(s"no unit $name in ${units(text).map(_.name)}"))

  // two loaders of a crate's labels: other names, other literals, a type ascription and a named argument order apart
  private val LoadA =
    """object Crates {
      |  def labelsOf(crateId: String, limit: Int): Seq[String] = {
      |    val rows = store.find(crateId, size = limit, order = "asc")
      |    if (rows.isEmpty) log.warn(s"no labels for $crateId")
      |    rows.filter(_.active).map(row => row.label.trim)
      |  }
      |}
      |""".stripMargin
  private val LoadB =
    """object Shelves {
      |  def namesOf(shelf: String, most: Int) = {
      |    val found: List[Row] = store.find(shelf, order = "desc", size = most)
      |    if (found.isEmpty) log.warn(s"nothing on $shelf")
      |    found.filter(_.active).map(entry => entry.label.trim)
      |  }
      |}
      |""".stripMargin

  "a unit's shape" should {
    "be the same for one concept renamed, retyped and with other literals" in {
      val a = unit(LoadA, "Crates.labelsOf")
      val b = unit(LoadB, "Shelves.namesOf")
      a.shape shouldBe b.shape
      a.bound shouldBe Seq("crateId", "limit", "rows", "row")
      a.literals should contain("\"asc\"")
    }

    "keep member and global names: another store call is another concept" in {
      val other = LoadB.replace("store.find", "cache.find")
      unit(LoadA, "Crates.labelsOf").shape should not be unit(other, "Shelves.namesOf").shape
      unit(LoadA, "Crates.labelsOf").shape should contain(".find")
    }

    "keep a call's type argument: a query of another table is another concept" in {
      val a = "object A { def all(id: Long) = run(quote(query[Crate].filter(_.id == lift(id)))) }"
      val b = "object B { def all(key: Long) = run(quote(query[Shelf].filter(_.id == lift(key)))) }"
      val c = "object C { def all(key: Long) = run(quote(query[Crate].filter(row => lift(key) == row.id))) }"
      unit(a, "A.all").shape should not be unit(b, "B.all").shape
      unit(a, "A.all").shape should contain("Crate")
      unit(c, "C.all").shape should contain("Term.Function")
    }

    "order the operands of an equality and named arguments canonically" in {
      val a = "object A { def f(x: Int, y: Int) = g(left = x, right = y) == h(x) }"
      val b = "object B { def f(p: Int, q: Int) = h(p) == g(right = q, left = p) }"
      unit(a, "A.f").shape shouldBe unit(b, "B.f").shape
    }

    "not desugar a for-comprehension into its flatMap chain" in {
      val a = "object A { def f(x: Box) = for { y <- x.open; z <- y.read } yield z.size }"
      val b = "object B { def f(x: Box) = x.open.flatMap(y => y.read.map(z => z.size)) }"
      unit(a, "A.f").shape should not be unit(b, "B.f").shape
      unit(a, "A.f").statements shouldBe 3
      unit(a, "A.f").logic shouldBe true
    }

    "leave out declared types, modifiers, annotations and imports; keep a type pattern's type" in {
      val a =
        """object A {
          |  @deprecated("old", "1") private def f(x: Int)(using c: Ctx): Either[Err, Int] = {
          |    import c.given
          |    x match { case e: Timeout => 1; case _ => 2 }
          |  }
          |}""".stripMargin
      val shape = unit(a, "A.f").shape
      shape should contain("Timeout")
      shape should not contain "Either"
      shape should not contain "deprecated"
      shape should not contain "Ctx"
    }

    "make a nested def a unit of its own and a val lambda a unit, qualified by its owners" in {
      val a =
        """class Shelf(rows: Seq[Int]) {
          |  val total: Seq[Int] => Int = xs => xs.sum
          |  def outer(n: Int): Int = { def inner(m: Int) = m + 1; inner(n) }
          |  val size = rows.size
          |}""".stripMargin
      units(a).map(u => (u.name, u.start)) shouldBe Seq(("Shelf.total", 2), ("Shelf.outer", 3), ("Shelf.outer.inner", 3))
    }

    "count a table of pairs as no logic, a symbolic computation as logic" in {
      unit("object A { def f = Map(\"a\" -> 1, \"b\" -> 2) }", "A.f").logic shouldBe false
      unit("object A { def f(x: Int) = x * 2 }", "A.f").logic shouldBe true
    }
  }

  "a source" should {
    "be unread, naming it, when it does not parse" in {
      ConceptUnits.unitsOf("lib/Broken.scala", "object Broken { def x( = 1 }").left.map(_.takeWhile(_ != ':')) shouldBe
        Left("lib/Broken.scala")
    }
  }

  "the tool" should {
    "write the sources' digests, the unread ones and the units" in {
      val root = Files.createTempDirectory("concept-units")
      try {
        Files.createDirectories(root.resolve("lib"))
        Files.write(root.resolve("lib/Crates.scala"), LoadA.getBytes(StandardCharsets.UTF_8))
        Files.write(root.resolve("lib/Broken.scala"), "object Broken { def x( = 1 }".getBytes(StandardCharsets.UTF_8))
        val out = root.resolve("units.json")
        ConceptUnits.main(Array("--root", root.toString, "--out", out.toString, "lib/Broken.scala", "lib/Crates.scala"))
        val written = new String(Files.readAllBytes(out), StandardCharsets.UTF_8)
        written should include(s"""{"sha256":"${ConceptUnits.sha256(LoadA)}","path":"lib/Crates.scala"}""")
        written should include(""""unread":{"lib/Broken.scala":"lib/Broken.scala:1:""")
        written should include(""""name":"Crates.labelsOf","start":2,"end":6""")
      } finally Files.walk(root).sorted(java.util.Comparator.reverseOrder()).forEach(p => Files.delete(p))
    }
  }
}
