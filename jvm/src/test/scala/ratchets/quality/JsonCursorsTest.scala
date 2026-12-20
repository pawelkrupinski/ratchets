package ratchets.quality

import ratchets.TestRules
import org.scalatest.matchers.should.Matchers
import org.scalatest.wordspec.AnyWordSpec

/** The hand-written circe cursor walks, one shape each that counts and the shapes that do not (lane J1, 2026-12-13). */
class JsonCursorsTest extends AnyWordSpec with Matchers {

  private val Service = "api/src/main/scala/org/example/api/Service.scala"

  private def found(source: String): Seq[String] =
    JsonCursors.of(MethodMeasures.parse(Service, source).fold(fail(_), identity)).map(_.what)

  "a cursor walk" should {
    "count a selection named hcursor" in {
      found("object O { def f(json: Json) = json.hcursor }") shouldBe Seq("hcursor")
    }

    "count each navigation call, plain or infix" in {
      found("object O { def f(c: Cursor) = c.downField(\"a\") }") shouldBe Seq("downField")
      found("object O { def f(c: Cursor) = c.downFields(\"a\") }") shouldBe Seq("downFields")
      found("object O { def f(c: Cursor) = c.downArray }") shouldBe Seq("downArray")
      found("object O { def f(c: Cursor) = c.downN(1) }") shouldBe Seq("downN")
      found("object O { def f(c: Cursor) = c downField \"a\" }") shouldBe Seq("downField")
    }

    "count a type reference to HCursor or ACursor, plain or qualified" in {
      found("object O { def f(c: HCursor) = 1 }") shouldBe Seq("HCursor")
      found("object O { val c: ACursor = null }") shouldBe Seq("ACursor")
      found("object O { val d: Decoder[Int] = (c: HCursor) => Right(1) }") shouldBe Seq("HCursor")
      found("class D extends Decoder[Int] { override def apply(c: HCursor) = Right(1) }") shouldBe Seq("HCursor")
      found("object O { def f(c: io.circe.HCursor) = 1 }") shouldBe Seq("HCursor")
    }

    "count each occurrence in source order" in {
      found("object O {\n def f(c: HCursor) =\n  c.downField(\"a\").as[Int]\n}") shouldBe Seq("HCursor", "downField")
    }
  }

  "everything else" should {
    "not count an import alone" in {
      found("import io.circe.{ACursor, HCursor}\nimport io.circe.HCursor\nobject O") shouldBe empty
    }

    "not count the typed circe shapes" in {
      found("object O { def f(s: String) = decode[Foo](s) }") shouldBe empty
      found("object O { def f(j: Json) = j.as[Foo] }") shouldBe empty
      found("object O { implicit val d: Decoder[Foo] = deriveDecoder[Foo] }") shouldBe empty
      found("object O { val d = Decoder.forProduct1(\"a\")(Foo.apply) }") shouldBe empty
      found("object O { val d = Decoder.decodeString.emap(parse) }") shouldBe empty
      found("object O { def f(j: Json) = j.mapObject(_.add(\"a\", Json.Null)) }") shouldBe empty
      found("object O { def f(o: JsonObject) = o.add(\"a\", Json.Null) }") shouldBe empty
      found("object O { def f(o: Option[Int]) = o.get }") shouldBe empty
    }

    "not count the word inside a string or a comment" in {
      found("object O { val s = \"json.hcursor.downField(HCursor)\" }") shouldBe empty
      found("object O { // json.hcursor, c.downField(\"a\"), HCursor\n val x = 1 /* ACursor */ }") shouldBe empty
    }

    "not count a different name" in {
      found("object O { def f(s: Stats) = s.downFieldCount + s.hcursorCount }") shouldBe empty
      found("object O { def f(c: HCursorLike, d: MyACursor) = 1 }") shouldBe empty
    }
  }

  "the rows" should {
    "count a source's cursor walks against limit 0, and explain each" in {
      val measurement = QualityReport.measureAll(
        Seq(
          QualityReport.SourceFile("m/src/main/scala/A.scala", "object A { def f(c: HCursor) = c.downField(\"a\") }"),
          QualityReport.SourceFile("m/src/main/scala/B.scala", "object B { def f(j: Json) = j.as[Int] }")
        ))
      JsonCursors.rows(measurement.jsonCursors) shouldBe
        Seq("limit\tjson-cursor\t0", "json-cursor\tm/src/main/scala/A.scala\t2")
      JsonCursors.explained(measurement.jsonCursors) shouldBe Seq(
        "json-cursor\tm/src/main/scala/A.scala\tfinding\tm/src/main/scala/A.scala:1\tHCursor",
        "json-cursor\tm/src/main/scala/A.scala\tfinding\tm/src/main/scala/A.scala:1\tdownField"
      )
    }
  }
}
