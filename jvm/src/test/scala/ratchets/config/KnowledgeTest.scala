package ratchets.config

import org.scalatest.matchers.should.Matchers
import org.scalatest.wordspec.AnyWordSpec
import ratchets.TestRules

class KnowledgeTest extends AnyWordSpec with Matchers {

  private val reason = "a stated reason of more than twenty characters"

  "no profile" should {
    "know the JDK and name no framework" in {
      val base = Knowledge.Base
      base.profiles shouldBe Seq("jdk")
      base.statefulTypes should contain("java.util.concurrent.")
      base.effectCalls should contain("java.lang.System#getenv")
      (base.statefulTypes ++ base.effectCalls ++ base.logCalls ++ base.clientCalls ++ base.routeBuilders)
        .filter(n => Seq("zio.", "io.getquill", "sttp.", "slf4j", "scalalogging", "pekko").exists(n.contains)) shouldBe empty
      base.sql.quote shouldBe empty
      base.endpoints.names shouldBe empty
    }
  }

  "a profile" should {
    "add its rows to the JDK's, each kind in its own list" in {
      val quill = Knowledge.of(Seq("quill"))
      quill.profiles shouldBe Seq("jdk", "quill")
      quill.statefulTypes should contain("io.getquill.context.")
      quill.sql.quote shouldBe Set("quote")
      quill.isDriverRun("io.getquill.context.ContextOperation$Single#execute") shouldBe true
      quill.isDriverRun("io.getquill.context.QueryExecution#apply") shouldBe false
      Knowledge.Base.isDriverRun("io.getquill.context.ContextOperation$Single#execute") shouldBe false
    }

    "be read from every profile file, each one parsing" in {
      TestRules.Profiles.foreach(name => Knowledge.profile(name).profiles shouldBe Seq(name))
      Knowledge.of(TestRules.Profiles).profiles should have size (TestRules.Profiles.size + 1)
    }

    "be refused when unknown, or when a row has the wrong shape" in {
      the[IllegalArgumentException] thrownBy Knowledge.of(Seq("no-such-framework")) should have message
        "measure-rules.tsv: unknown profile `no-such-framework` (no resource /ratchets/profiles/no-such-framework.tsv)"
      an[IllegalArgumentException] should be thrownBy Knowledge.parse("p", Seq("stateful"))
      an[IllegalArgumentException] should be thrownBy Knowledge.parse("p", Seq("driver-run\tonly.owner"))
      an[IllegalArgumentException] should be thrownBy Knowledge.parse("p", Seq("mystery\tvalue"))
    }
  }

  "a driver run" should {
    "name a package by a trailing dot and a class by itself, a method prefix by a trailing star" in {
      val run = Knowledge.DriverRun("java.net.http.HttpClient", Seq("send*"))
      run.runs("java.net.http.HttpClient", "sendAsync") shouldBe true
      run.runs("java.net.http.HttpClient$Builder", "sendAsync") shouldBe false
      Knowledge.DriverRun("sttp.client3.", Seq("send")).runs("sttp.client3.impl.X", "send") shouldBe true
    }

    "name classes by a glob, an object's `$` ignored, and leave out the names led by `-`" in {
      val handles = Knowledge.DriverRun("org.mongodb.*MongoCollection", Seq("*", "-with*", "-get*", "-name"))
      handles.runs("org.mongodb.scala.MongoCollection", "find") shouldBe true
      handles.runs("org.mongodb.scala.MongoCollection$", "insertOne") shouldBe true
      handles.runs("org.mongodb.scala.MongoCollection", "withCodecRegistry") shouldBe false
      handles.runs("org.mongodb.scala.MongoCollection", "getNamespace") shouldBe false
      handles.runs("org.mongodb.scala.MongoCollection", "name") shouldBe false
      handles.runs("org.mongodb.scala.MongoDatabase", "find") shouldBe false
      handles.runs("com.mongodb.client.MongoCollection", "find") shouldBe false
    }
  }

  "the mongo-scala-driver and play-ws profiles" should {
    "count a handle's request and an Observable's run, never an accessor or a composition; a WS request's verb" in {
      val mongo = Knowledge.of(Seq("mongo-scala-driver"))
      mongo.isDriverRun("org.mongodb.scala.MongoCollection#find()") shouldBe true
      mongo.isDriverRun("org.mongodb.scala.MongoCollection#withDocumentClass") shouldBe false
      mongo.isDriverRun("org.mongodb.scala.FindObservable#toFuture()") shouldBe true
      mongo.isDriverRun("org.mongodb.scala.FindObservable#map") shouldBe false
      mongo.isDriverRun("com.mongodb.reactivestreams.client.AggregatePublisher#first") shouldBe false
      mongo.isDriverRun("com.mongodb.client.FindIterable#first") shouldBe true
      val ws = Knowledge.of(Seq("play-ws"))
      ws.isDriverRun("play.api.libs.ws.StandaloneWSRequest#get()") shouldBe true
      ws.isDriverRun("play.api.libs.ws.StandaloneWSRequest#withHttpHeaders") shouldBe false
      ws.isDriverRun("play.api.libs.ws.WSClient#url") shouldBe false
    }
  }

  "every profile file" should {
    "parse" in {
      val directory = ratchets.LibraryTree.file("jvm/src/main/resources/ratchets/profiles")
      val names = java.nio.file.Files.list(directory).toArray.toSeq.map(_.toString).collect {
        case path if path.endsWith(".tsv") => java.nio.file.Paths.get(path).getFileName.toString.stripSuffix(".tsv")
      }
      names.size should be > 30
      names.foreach(name => Knowledge.profile(name).profiles shouldBe Seq(name))
    }
  }

  "the measure rules" should {
    "read the profile and layout rows, a comma list or one row each" in {
      val rules = MeasureRules.parse(
        Seq(
          s"profile\tzio,quill\t$reason",
          s"profile\ttapir\t$reason",
          s"excluded-module\ttooling\t$reason",
          s"test-kit-module\tsupport\t$reason",
          s"wire-module-suffix\t_api\t$reason",
          s"not-entity-id\tinstanceId\t$reason"))
      rules.profiles shouldBe Seq("zio", "quill", "tapir")
      rules.excludedModules shouldBe Seq("tooling")
      rules.isWireSource("orders_api/src/main/scala/A.scala") shouldBe true
      rules.isWireSource("orders/src/main/scala/A.scala") shouldBe false
      rules.notEntityIdNames shouldBe Set("instanceId")
    }

    "refuse an unknown profile, a repeated row and a row without a reason" in {
      an[IllegalArgumentException] should be thrownBy MeasureRules.parse(Seq(s"profile\tnope\t$reason"))
      an[IllegalArgumentException] should be thrownBy MeasureRules.parse(
        Seq(s"excluded-module\ta\t$reason", s"excluded-module\ta\t$reason"))
      an[IllegalArgumentException] should be thrownBy MeasureRules.parse(Seq("profile\tzio\tshort"))
      an[IllegalArgumentException] should be thrownBy MeasureRules.parse(Seq(s"profile\t,\t$reason"))
    }

    "enable no profile by default, so the layout rows are empty too" in {
      MeasureRules.Empty.knowledge.profiles shouldBe Seq("jdk")
      MeasureRules.Empty.excludedModules shouldBe empty
      MeasureRules.Empty.isWireSource("a_endpoints/x/Y.scala") shouldBe false
    }
  }

  "a json-parse row" should {
    "name an object and a method, refused otherwise" in {
      val refused = intercept[IllegalArgumentException](Knowledge.parse("probe", Seq("json-parse\tparse")))
      refused.getMessage should include("a `json-parse` row is `<Object>.<method>`, not `parse`")
      Knowledge.parse("probe", Seq("json-parse\tJson.parse")).json.parses shouldBe Set("Json" -> "parse")
    }
  }

  "a knowledge built without json names" should {
    "hold none" in {
      val none = Seq.empty[String]
      val built = Knowledge(
        Seq("jdk"), none, none, none, none, none, Seq.empty, none, none, none,
        Knowledge.SqlNames(Set.empty, Set.empty), Knowledge.EndpointNames(Set.empty, none, Set.empty), Set.empty, Set.empty)
      built.json.parses shouldBe empty
    }
  }
}
