package ratchets.bytecode

import ratchets.bytecode.ClassReferences.{Compiled, Field, Method, Shape}
import ratchets.bytecode.DeadCode.{Candidate, EntryPoints, Model, Source, SourceSide}
import org.scalatest.concurrent.{Signaler, ThreadSignaler, TimeLimits}
import org.scalatest.matchers.should.Matchers
import org.scalatest.time.{Seconds, Span}
import org.scalatest.wordspec.AnyWordSpec

/** The dead-code finder (DeadCode.scala) over a hand-built model of Zinc's record and the
  * class files: which production classes and methods it reports, which entry points it keeps, and its coverage.
  */
class DeadCodeSpec extends AnyWordSpec with Matchers with TimeLimits {

  private given Signaler = ThreadSignaler

  private val Public = 0x0001
  private val Private = 0x0002
  private val Static = 0x0008
  private val Synthetic = 0x1000

  private def method(name: String, flags: Int = Public) =
    Method(name, "()V", (flags & Private) != 0, Set.empty, Set.empty, flags)

  private def compiled(
      name: String,
      methods: Seq[Method],
      interfaces: Seq[String] = Nil,
      fields: Seq[String] = Nil): Compiled =
    Compiled(
      name,
      Set.empty,
      Shape.empty.copy(
        interfaces = interfaces,
        fields = fields.map(f => Field(f, isStatic = false, isFinal = true, Nil)),
        methods = methods))

  private def loopingClass(name: String, superName: String): Compiled =
    Compiled(name, Set.empty, Shape.empty.copy(superName = superName, methods = Seq(method("go"))))

  private def production(name: String, compiledClasses: Seq[Compiled], text: String = "") =
    shared(s"api/src/main/scala/${name.replace('.', '/')}.scala", Seq(name), compiledClasses, text)

  // a source of several top-level classes: each class file belongs to the class its binary name says
  private def shared(path: String, names: Seq[String], compiledClasses: Seq[Compiled], text: String) =
    Source(
      "api",
      path,
      side = SourceSide.Main,
      names,
      compiledClasses.map(c => c.name -> names.find(n => c.name.stripSuffix("$") == n).getOrElse(names.head)).toMap,
      compiledClasses,
      text
    )

  private val sources = Seq(
    production("p.Boot", Seq(compiled("p.Boot", Seq(method("main"))))),
    production(
      "p.Service",
      Seq(
        compiled(
          "p.Service",
          Seq(
            method("called"),
            method("uncalled"),
            method("seam"),
            method("hidden", Private),
            method("bridged", Public | Synthetic),
            method("amount"),
            method("amountCodec"),
            method("given_Encoder_Service"),
            method("run"),
            method("copy"),
            method("withDefault$default$1")
          ),
          interfaces = Seq("java.lang.Runnable"),
          fields = Seq("amount")
        )),
      text = "class Service { implicit val amountCodec: Codec[Amount] = ??? }"
    ),
    production("p.Lonely", Seq(compiled("p.Lonely", Seq(method("alone"))))),
    production("p.Seam", Seq(compiled("p.Seam", Seq(method("fake"))))),
    production("p.QuartzJob", Seq(compiled("p.QuartzJob", Seq(method("execute")), interfaces = Seq("org.quartz.Job")))),
    production(
      "p.Codecs",
      Seq(compiled("p.Codecs$", Seq(method("orderCodec")))),
      text = "given orderCodec: Codec[Order]"),
    // the companion class's static forwarder of a library trait's method its object mixes in
    production(
      "p.Status",
      Seq(
        compiled("p.Status", Seq(method("withName", Public | Static))),
        compiled("p.Status$", Seq(method("withName")), interfaces = Seq("enumeratum.Enum")))
    ),
    // the second top-level class of a file has the main
    shared(
      "api/src/main/scala/p/Two.scala",
      Seq("p.Alpha", "p.Beta"),
      Seq(compiled("p.Alpha$", Nil), compiled("p.Beta$", Seq(method("main")))),
      "object Alpha\nobject Beta { def main(args: Array[String]): Unit = () }"
    ),
    // a sibling names a class only inside an inline macro (a Quill quotation): its class files do not
    shared(
      "api/src/main/scala/p/Repo.scala",
      Seq("p.Repo", "p.Row"),
      Seq(compiled("p.Repo", Nil), compiled("p.Row", Nil)),
      "class Repo { inline def rows = quote(querySchema[Row](\"rows\")) }\ncase class Row(a: Int)"
    ),
    // Zinc records no used names for Java: a Java source's identifiers stand in for them
    Source(
      "kraken_client",
      "kraken_client/src/main/java/p/Client.java",
      side = SourceSide.Main,
      Seq("p.Client"),
      Map("p.Client" -> "p.Client"),
      Seq(compiled("p.Client", Seq(method("send"), method("unsent")))),
      "class Client { public void send() {} public void unsent() {} void go() { send(); } }"
    ),
    Source("api", "api/src/test/scala/p/ServiceTest.scala", side = SourceSide.Test, Seq("p.ServiceTest")),
    Source("api_it", "api_it/src/test/scala/p/SeamIt.scala", side = SourceSide.Test, Seq("p.SeamIt"))
  )

  private val model = Model(
    sources,
    dependencies = Seq(
      "p.Boot" -> "p.Service",
      "p.Boot" -> "p.Codecs",
      "p.Boot" -> "p.Status",
      "p.Boot" -> "p.Repo",
      "p.Boot" -> "p.Client",
      "p.ServiceTest" -> "p.Service",
      "p.SeamIt" -> "p.Seam"
    ),
    usedNames = Map("p.Boot" -> Set("Service", "called"), "p.ServiceTest" -> Set("seam", "uncalled2"))
  )

  private val entryPoints = EntryPoints(
    DeadCode.mentions("org.quartz.jobs = [ p.QuartzJob ]"),
    {
      case "java.lang.Runnable" => Set("run")
      case "org.quartz.Job"     => Set("execute")
      case "enumeratum.Enum"    => Set("withName")
      case _                    => Set.empty
    }
  )

  private lazy val found = DeadCode.find(model, entryPoints)

  private def candidate(kind: String, verdict: String, name: String) =
    Candidate(kind, verdict, name, "api", s"api/src/main/scala/${name.split('.').take(2).mkString("/")}.scala")

  "the dead-code finder" should {
    "report a class no other class depends on, and one only test-side classes depend on" in {
      found.candidates.filter(_.kind == "class") shouldBe Seq(
        candidate("class", "test-only", "p.Seam"),
        Candidate("class", "unreferenced", "p.Alpha", "api", "api/src/main/scala/p/Two.scala"),
        candidate("class", "unreferenced", "p.Lonely")
      )
    }

    "report a public method no class uses the name of, and one only tests use, never a dead class's own" in {
      found.candidates.filter(_.kind == "method") shouldBe Seq(
        candidate("method", "test-only", "p.Service.seam"),
        Candidate(
          "method",
          "unreferenced",
          "p.Client.unsent",
          "kraken_client",
          "kraken_client/src/main/java/p/Client.java"),
        candidate("method", "unreferenced", "p.Service.uncalled")
      )
    }

    "keep a main, a class a non-Scala file names, a given or implicit, an accessor, a library override, synthetics, a static forwarder, a class a sibling names in the text and a method a Java source calls" in {
      val names = found.candidates.map(_.name).toSet
      names should contain noneOf ("p.Boot", "p.QuartzJob", "p.Codecs", "p.Codecs.orderCodec", "p.Service.amountCodec")
      names should contain noneOf (
        "p.Service.given_Encoder_Service",
        "p.Service.amount",
        "p.Service.run",
        "p.QuartzJob.execute")
      names should contain noneOf ("p.Service.hidden", "p.Service.bridged", "p.Service.copy")
      names should contain noneOf ("p.Beta", "p.Row", "p.Status.withName", "p.Client.send")
      names.exists(_.contains("$default")) shouldBe false
    }

    "count what it scanned: production classes, public methods read, entry points and implicits kept" in {
      found.coverage shouldBe DeadCode.Coverage(
        modules = 2,
        sources = 10,
        classes = 12,
        methods = 8,
        entryClasses = 3,
        implicitMethods = 3)
      found.coverage.line should startWith(
        "# coverage: 12 production classes and 8 public methods scanned in 2 modules")
    }
  }

  "a production source with no class file" should {
    "be reported as unreferenced, and a dependency on a name no source owns is no use of any class" in {
      val aliases = production("p.Aliases", Nil, text = "type Name = String")
      val alone = DeadCode.find(Model(Seq(aliases), Seq("p.Aliases" -> "p.Library"), Map.empty), entryPoints)
      alone.candidates shouldBe Seq(candidate("class", "unreferenced", "p.Aliases"))
      alone.coverage.classes shouldBe 1
    }
  }

  "class files whose superclasses loop (stale outputs after a rename)" should {
    "end the supertype walk and still be read" in {
      val looping = Model(
        Seq(
          production("p.Ping", Seq(loopingClass("p.Ping", "p.Pong"))),
          production("p.Pong", Seq(loopingClass("p.Pong", "p.Ping")))),
        Seq("p.Ping" -> "p.Pong", "p.Pong" -> "p.Ping"),
        Map.empty
      )
      // a loop with no guard recurses until the stack overflows; the limit turns a hang into a failure too
      val read = failAfter(Span(20, Seconds))(DeadCode.find(looping, entryPoints))
      read.coverage.classes shouldBe 2
    }
  }

  "an implicit search's candidates" should {
    "be every implicit definition and named given of a source, by name" in {
      DeadCode.implicitNames("""implicit val a: A = ???
          |final implicit lazy val b: B = ???
          |implicit def c[T]: C[T] = ???
          |implicit object D extends E
          |implicit class Rich(x: Int)
          |given f: F = ???
          |given g[T]: G[T] = ???
          |given H = ???
          |def plain(implicit i: I) = ???""".stripMargin) shouldBe Set("a", "b", "c", "D", "Rich", "f", "g")
    }
  }

  "a Java source's uses" should {
    "be its identifiers but a method's declaration, a call after a keyword kept" in {
      val uses = DeadCode.javaUses(
        "class Client { public void send() {} public List<String> unsent() { return send(); } void go() { new X(); } }")
      uses should contain allOf ("send", "List", "String", "X", "Client")
      uses.count(_ == "send") shouldBe 1
      uses should contain noneOf ("unsent", "go")
    }
  }

  "a mention" should {
    "name a class by its full name or a dotted prefix of a longer one, a binary `$` read as a dot" in {
      val mentioned = DeadCode.mentions("job.class = \"io.b.Job\"\nlogger io.b.Outer$Inner.method")
      mentioned("io.b.Job") shouldBe true
      mentioned("io.b.Outer.Inner") shouldBe true
      mentioned("io.b.Outer") shouldBe true
      mentioned("io.b.Other") shouldBe false
    }

    "be read from a Scala string literal holding a dotted name" in {
      DeadCode.stringLiterals("""Class.forName("io.b.Job"); log("not a name"); val k = "a.b"""") shouldBe
        Seq("io.b.Job", "a.b")
    }
  }
}
