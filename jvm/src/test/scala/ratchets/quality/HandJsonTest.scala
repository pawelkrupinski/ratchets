package ratchets.quality

import ratchets.config.Knowledge

import scala.meta.*

import org.scalatest.flatspec.AnyFlatSpec
import org.scalatest.matchers.should.Matchers

/** The hand-parsed JSON (the play-json profile's names), one shape each that counts and its twin that does not. */
class HandJsonTest extends AnyFlatSpec with Matchers {

  private val PlayJson = Knowledge.of(Seq("play-json")).json
  private def tree(source: String): Source = MethodMeasures.parse("Example.scala", source).fold(fail(_), identity)
  private def found(source: String): Seq[String] = HandJson.of(tree(source), PlayJson).map(_.what)

  "a lookup" should "count on a value, each operator once, the method form too" in {
    found("""object O { def f(js: JsValue) = (js \ "a" \ "b").as[Int] }""") shouldBe Seq("lookup \\", "lookup \\")
    found("""object O { def f(js: JsValue) = (js \\ "a").map(_.as[String]) }""") shouldBe Seq("lookup \\\\")
    found("""object O { def f(js: JsValue) = (js \ 0).as[Int] }""") shouldBe Seq("lookup \\")
    found("""object O { def f(js: JsValue) = js.\("a").as[Int] }""") shouldBe Seq("lookup \\")
  }

  it should "not count on a path rooted at __ or JsPath: a Reads being built" in {
    found("""object O { val r = ((__ \ "a" \ "b").read[Int] and (JsPath \ "c").readNullable[String])(Pair.apply) }""") shouldBe empty
    found("""object O { val r = __.\("a").read[Int] }""") shouldBe empty
  }

  it should "count inside a Reads too: a Reads takes its fields by path" in {
    found("""object O { val r: Reads[Pair] = Reads(js => JsSuccess(Pair((js \ "a").as[Int]))) }""") shouldBe Seq("lookup \\")
  }

  "a node match" should "count outside a Reads, an extractor or a typed pattern" in {
    found("object O { def f(js: JsValue) = js match { case JsObject(fs) => fs.size; case JsArray(xs) => xs.size; case _ => 0 } }") shouldBe
      Seq("node match JsObject", "node match JsArray")
    found("object O { def f(js: JsValue) = js match { case o: JsObject => 1; case s: play.api.libs.json.JsString => 2; case _ => 0 } }") shouldBe
      Seq("node match JsObject", "node match JsString")
  }

  it should "count a qualified extractor, and inside a call of a qualified function that is no decoder" in {
    found("object O { def f(js: JsValue) = js match { case play.api.libs.json.JsObject(fs) => 1; case _ => 0 } }") shouldBe Seq("node match JsObject")
    found("object O { def f(js: JsValue) = a.b.c(js match { case JsObject(fs) => 1; case _ => 0 }) }") shouldBe Seq("node match JsObject")
  }

  it should "not count inside a Reads: a lenient scalar's" in {
    found("object O { val r: Reads[Int] = Reads { case JsString(s) => JsSuccess(s.toInt); case JsNumber(n) => JsSuccess(n.toInt); case _ => JsError(\"x\") } }") shouldBe empty
    found("object O { val r = Reads.of[String].orElse(Reads[String] { case JsNumber(n) => JsSuccess(n.toString); case _ => JsError(\"x\") }) }") shouldBe empty
    found("object O { given Reads[Int] = new Reads[Int] { def reads(js: JsValue) = js match { case JsNumber(n) => JsSuccess(n.toInt); case _ => JsError(\"x\") } } }") shouldBe empty
    found("object O { val f: Format[Int] = Format(Reads { case JsNumber(n) => JsSuccess(n.toInt); case _ => JsError(\"x\") }, Writes(JsNumber(_))) }") shouldBe empty
  }

  "a raw decode" should "count into a node type, not into a class" in {
    found("object O { def f(js: JsValue) = js.as[JsObject].fields.size }") shouldBe Seq("raw decode js.as[JsObject]")
    found("object O { def f(js: JsValue) = js.asOpt[Seq[JsValue]].size }") shouldBe Seq("raw decode js.asOpt[Seq[JsValue]]")
    found("object O { def f(js: JsValue) = js.validate[Map[String, JsValue]] }") shouldBe Seq("raw decode js.validate[Map[String, JsValue]]")
    found("object O { def f(js: JsValue) = js.as[Pair] }") shouldBe empty
  }

  "a parse" should "count kept as a JsValue, not decoded at once into a class" in {
    found("object O { def f(s: String) = Json.parse(s) }") shouldBe Seq("parse kept as a node")
    found("object O { def f(s: String) = Json.parse(s).as[Pair] }") shouldBe empty
    found("object O { def f(s: String) = Json.parse(s).validate[Seq[Pair]] }") shouldBe empty
    found("object O { def f(s: String) = Json.parse(s).validate(reads) }") shouldBe Seq("parse kept as a node")
    found("object O { def f(s: String) = Json.parse(s).as[JsObject] }") shouldBe Seq("raw decode Json.parse(s).as[JsObject]", "parse kept as a node")
  }

  "a write" should "not count: only reading is measured" in {
    found("""object O { def f(a: Int) = Json.obj("a" -> a) ++ JsObject(Seq("b" -> JsString("c"))) }""") shouldBe empty
  }

  "the rows" should "count a source's hand-parsed JSON against limit 0, and explain each, only when a profile names the measure" in {
    val sources = Seq(
      QualityReport.SourceFile("m/src/main/scala/A.scala", """object A { def f(js: JsValue) = (js \ "a").as[Int] }"""),
      QualityReport.SourceFile("m/src/main/scala/B.scala", "object B { def f(js: JsValue) = js.as[Pair] }"))
    val measurement = QualityReport.measureAll(sources, ratchets.config.MeasureRules.Empty.copy(profiles = Seq("play-json")))
    HandJson.rows(measurement.handJson, PlayJson) shouldBe Seq("limit\thand-json\t0", "hand-json\tm/src/main/scala/A.scala\t1")
    HandJson.explained(measurement.handJson) shouldBe
      Seq("hand-json\tm/src/main/scala/A.scala\tfinding\tm/src/main/scala/A.scala:1\tlookup \\")
    val off = QualityReport.measureAll(sources)
    off.handJson.values.flatten shouldBe empty
    HandJson.rows(off.handJson, Knowledge.Base.json) shouldBe empty
  }

  "a path built from a path root" should "stay a Reads being built through a lookup method call" in {
    found("""object O { val r = (__.\("a") \ "b").read[Int] }""") shouldBe empty
    found("""object O { def f(v: Value) = (v.\("a") \ "b").as[Int] }""") shouldBe Seq("lookup \\", "lookup \\")
    found("""object O { def f(js: JsValue) = (js.value \ "b").as[Int] }""") shouldBe Seq("lookup \\")
  }

  "a node match inside a decoder" should "be none through each shape of the decoder's name, and counted elsewhere" in {
    val match1 = "{ case JsNumber(n) => JsSuccess(n.toInt); case _ => JsError(\"x\") }"
    found(s"object O { val r = Reads.apply$match1 }") shouldBe empty
    found(s"object O { val r = Reads[Int]$match1 }") shouldBe empty
    found(s"object O { val r = Format.of[Int]$match1 }") shouldBe empty
    found(s"object O { val r = convert$match1 }") shouldBe Seq("node match JsNumber")
    found(s"object O { val r = other.apply$match1 }") shouldBe Seq("node match JsNumber")
    found(s"object O { val r = Reads.of[Int] $match1 }") shouldBe empty
  }

  it should "be none inside an anonymous decoder's own helper, however its type is written" in {
    found("object O { val r = new Reads[Int] { def helper(js: JsValue) = js match { case JsNumber(n) => 1; case _ => 0 } } }") shouldBe empty
    found("object O { val r = new Reads { def helper(js: JsValue) = js match { case JsNumber(n) => 1; case _ => 0 } } }") shouldBe empty
    found("object O { val r = new Ordering[Int] { def helper(js: JsValue) = js match { case JsNumber(n) => 1; case _ => 0 } } }") shouldBe
      Seq("node match JsNumber")
    found("object O { val r = new play.api.libs.json.Reads[Int] { def helper(js: JsValue) = js match { case JsNumber(n) => 1; case _ => 0 } } }") shouldBe empty
  }
}
