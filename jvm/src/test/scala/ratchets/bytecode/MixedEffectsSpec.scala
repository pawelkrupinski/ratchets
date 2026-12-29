package ratchets.bytecode

import ratchets.TestRules
import java.nio.file.Files

import scala.jdk.CollectionConverters.*

import org.scalatest.matchers.should.Matchers
import ratchets.LibraryTree
import org.scalatest.wordspec.AnyWordSpec

/** The effect sites and touches (project/MixedEffects.scala, `sbt effectSites`) of the fixture's class files
  * (ratchets.bytecode.effectfixture, compiled into this test configuration): every call performing IO, on its line,
  * outside the adapters the effect rules name, and every direct touch of the clock, a process or the environment.
  */
class MixedEffectsSpec extends AnyWordSpec with Matchers {

  private val fixture = "ratchets.bytecode.effectfixture"
  private val directory = "jvm/src/test/scala/ratchets/bytecode/effectfixture"
  private val path = s"$directory/Shapes.scala"
  private val sources = Seq(
    MixedEffects.Source(path, CouplingFixtures.compiled(fixture)),
    MixedEffects.Source(s"$directory/repo/Adapters.scala", CouplingFixtures.compiled(s"$fixture.repo"))
  )
  private val rules = MixedEffects.Rules(
    adapters = Seq("**/repo/**"),
    roots = Seq("**/Main.scala"),
    routeBuilderPrefixes = Seq(s"$fixture."),
    knowledge = TestRules.knowledge)

  /** The fixture's lines marked `// site: <what>`, by what. */
  private lazy val marked: Map[String, Int] = {
    val file = LibraryTree.file(path)
    Files
      .readAllLines(file)
      .asScala
      .zipWithIndex
      .collect {
        case (line, i) if line.contains("// site: ") => line.split("// site: ")(1).trim -> (i + 1)
      }
      .toMap
  }
  private lazy val sites = MixedEffects.sites(sources, rules)
  private def at(what: String): Seq[MixedEffects.Site] = sites.filter(_.line == marked(what))

  // THE CONSTRUCTION SITES (MixedEffects.constructionSites): the IO reached while an object or class is built
  private val built = "ratchets.bytecode.constructionfixture"
  private val builtPath = "jvm/src/test/scala/ratchets/bytecode/constructionfixture/Built.scala"
  private lazy val builtSource = MixedEffects.Source(builtPath, CouplingFixtures.compiled(built))
  private lazy val builtMarked: Map[String, Int] =
    Files
      .readAllLines(LibraryTree.file(builtPath))
      .asScala
      .zipWithIndex
      .collect { case (line, i) if line.contains("// built: ") => line.split("// built: ")(1).trim -> (i + 1) }
      .toMap
  // the fixture's adapter (FileSizes) is one by its shape
  private val builtRules = rules.copy(adapterShapes = Set(MixedEffects.AdapterShape.PortWithIo))
  private lazy val constructions = MixedEffects.constructionSites(Seq(builtSource), builtRules)
  private def builtAt(what: String): Seq[String] =
    constructions.filter(_.line == builtMarked(what)).map(_.typeName.stripPrefix(built + "."))

  "a construction site" should {
    "be every IO a type's body reaches, on its line, and nothing else" in {
      builtMarked should have size 11
      constructions.map(_.line).toSet shouldBe builtMarked.values.toSet
    }

    "be a class body's val, an object's body, a private method or a forced lazy val the body calls" in {
      builtAt("class val") shouldBe Seq("ClockAtBirth")
      builtAt("object val") shouldBe Seq("FilesAtLoad$")
      builtAt("through a method") shouldBe Seq("LoadsInBody")
      builtAt("forced lazy") shouldBe Seq("ForcesLazy")
      constructions
        .find(_.line == builtMarked("through a method"))
        .map(_.reaches.split(" -> ").last.stripSuffix("()")) shouldBe Some("java.nio.file.Files#readAllLines")
    }

    "be a lambda a combinator runs at once, a pool started, a warning logged, another type built" in {
      builtAt("combinator lambda") shouldBe Seq("MapsAtBirth")
      builtAt("pool") shouldBe Seq("PoolAtBirth")
      builtAt("warn log") shouldBe Seq("WarnsAtLoad$")
      builtAt("built class") shouldBe Seq("BuildsClocked")
      builtAt("adapter's method") shouldBe Seq("AsksSizes")
    }

    "charge a trait's or a parent's body to that type once, never to the classes extending it" in {
      builtAt("trait body") shouldBe Seq("StampedAtMix")
      builtAt("parent body") shouldBe Seq("ExistsAtBirth")
      constructions.map(_.typeName.stripPrefix(built + ".")).filter(t => t == "MixesStamped" || t == "ExistsChild") shouldBe
        empty
    }

    "leave out a lazy val never forced, a kept lambda, a method, a kept by-name or lambda, an anonymous class, an adapter built, info logging" in {
      val none = Set(
        "LazyOnly", "KeepsReader", "KeepsSizer$", "BuildsKeeper", "ReadsOnCall", "Later", "BuildsLater", "MakesAnonymous$",
        "FileSizes", "BuildsSizes", "Pairing", "BuildsPairing", "PairsAtBirth", "TaskAtBirth", "ReturnsReader")
      constructions.map(_.typeName.stripPrefix(built + ".")).filter(t => none(t) || t.contains("$anon")) shouldBe empty
      constructions.filter(_.typeName.endsWith("WarnsAtLoad$")).map(_.line) shouldBe Seq(builtMarked("warn log"))
    }

    "leave out the composition roots' and the adapter rows' sources" in {
      MixedEffects.constructionSites(Seq(builtSource), builtRules.copy(adapters = Seq(builtPath))) shouldBe empty
      MixedEffects.constructionSites(Seq(builtSource), builtRules.copy(roots = Seq(builtPath))) shouldBe empty
    }
  }

  "a site's relation to a task" should {
    "be through when its path runs into a task body, body when its own method is one, else empty" in {
      val tasks = Set("a.Jobs#run")
      MixedEffects.taskOf("a.Jobs#run", Nil, tasks) shouldBe "body"
      MixedEffects.taskOf("a.Jobs#arm", Seq("a.Other#go", "a.Jobs#run$$anonfun$1"), tasks) shouldBe "through"
      MixedEffects.taskOf("a.Jobs#arm", Seq("a.Other#go"), tasks) shouldBe ""
    }
  }

  "the `adapter-by-shape port-with-io` rule" should {
    val shaped = Seq(MixedEffects.Source(s"$directory/shaped/Shaped.scala", CouplingFixtures.compiled(s"$fixture.shaped")))
    def owners(rules: MixedEffects.Rules): Set[String] =
      MixedEffects.sites(shaped, rules).map(_.method.takeWhile(_ != '#').stripPrefix(s"$fixture.shaped.")).toSet

    "leave out the sites of a port's implementation doing IO itself, and only when the rules name the shape" in {
      owners(rules) should contain allOf ("SystemStamps", "Stopper")
      val byShape = rules.copy(adapterShapes = Set(MixedEffects.AdapterShape.PortWithIo))
      owners(rules) should contain("SystemInheritedStamps")
      owners(byShape) should not contain "SystemStamps"
      owners(byShape) should not contain "SystemInheritedStamps"
      owners(byShape) should contain allOf ("Stopper", "Uses")
      MixedEffects.sites(shaped, byShape).filter(_.method.contains("Uses#")).map(_.entry) shouldBe
        Seq(s"$fixture.shaped.SystemStamps#now")
    }

    "be read from its row, an unknown shape refused" in {
      MixedEffects.Rules
        .parse(Seq("adapter\t**/repo/**\tthe repositories: database adapters", "adapter-by-shape\tport-with-io\ta port's implementation doing IO itself"))
        .adapterShapes shouldBe Set(MixedEffects.AdapterShape.PortWithIo)
      an[IllegalArgumentException] should be thrownBy MixedEffects.Rules.parse(
        Seq("adapter\t**/repo/**\tthe repositories: database adapters", "adapter-by-shape\tby-name\tsome other shape of adapter"))
    }
  }

  "an effect site" should {
    "be every call reaching IO outside an adapter, and no other line" in {
      marked should have size 33
      sites.map(_.line).toSet shouldBe marked.values.toSet
      at("port").map(_.reaches) shouldBe
        Seq(s"$fixture.repo.ClockStamps#now -> java.time.Clock#instant()")
      at("direct clock").map(_.reaches) shouldBe Seq("java.lang.System#currentTimeMillis")
      at("environment").map(_.reaches) shouldBe Seq("scala.sys.package$#env")
      // resolving a name is IO; the predicates of an address already in hand (Shapes.isPrivate) are not
      at("dns lookup").map(_.reaches.takeWhile(_ != '(')) shouldBe Seq("java.net.InetAddress#getByName")
    }

    "be a lambda's own, and a task's body, never the hand-over" in {
      at("lambda").map(_.method).head should startWith(s"$fixture.Refresher#stamped$$$$anonfun$$")
      at("task").map(s => (s.method.contains("$$anonfun$"), s.task)) shouldBe Seq(true -> "body")
    }

    "be a request handler's own, naming it, and only serving where a call builds a route" in {
      def tasks(what: String): Seq[String] = at(what).map(_.task).sorted
      val handlers = Seq("handler", "second handler").map(at(_).map(_.task).filter(_.startsWith("request:")).distinct)
      handlers.map(_.size) shouldBe Seq(1, 1)
      handlers.flatten.distinct should have size 2
      handlers.flatten.foreach(_ should startWith(s"request:$fixture.Controller#"))
      tasks("handler").filterNot(_.startsWith("request:")) shouldBe Seq("serving")
      tasks("interpreter's read") shouldBe Seq("")
      tasks("routes built elsewhere") shouldBe Seq("serving")
      MixedEffects.isRouteBuilder("org.example.api.requestauth.EndpointInterpreter#toRoute1", Seq("org.example.")) shouldBe true
      MixedEffects.isRouteBuilder("sttp.tapir.server.ServerEndpoint$#serverLogic", rules.routeBuilders) shouldBe true
      MixedEffects.isRouteBuilder("org.example.api.Views#getRoutes", Seq("org.example.")) shouldBe false
      MixedEffects.isRouteBuilder("org.other.Lib#toRoute", Seq("org.example.")) shouldBe false
    }

    "be a method reference's handler: each endpoint's own, the bridge casting its argument none of its own" in {
      // a route's call of its handler is made in the handler's lambda, whose own call is the method's: its site is the
      // route line's, and its task the lambda that calls the method, never the bridge's number read as another lambda
      def requests(what: String): Seq[String] = at(what).map(_.task)
      val routes = Seq("route first", "route second", "route twice").map(requests)
      routes.foreach(_.size shouldBe 1)
      routes.flatten.foreach(_ should startWith(s"request:$fixture.MethodReferences#"))
      routes.flatten.distinct should have size 3
      // the method's own reads run in no lambda: the chain reaches them through the handler that calls the method
      requests("method reference first") shouldBe Seq("")
      requests("method reference twice before") shouldBe requests("method reference twice after")
    }

    "name the made object a call reads: its class, so two different keys are told apart and one key twice is not" in {
      def operands(what: String): String = at(what).map(_.operands).head
      val payment = operands("key payment")
      val creation = operands("key creation")
      payment should include(s"N:$fixture.repo.OperationKey$$Payment")
      creation should include(s"N:$fixture.repo.OperationKey$$Creation")
      operands("key payment first") shouldBe operands("key payment second")
      operands("key payment first") shouldBe payment
    }

    "name a call's singleton member and see through a concatenated path: two resources apart, one resource twice not" in {
      def operands(what: String): String = at(what).map(_.operands).head
      operands("vendor wallets") should include("Role$Wallets$.MODULE$")
      operands("vendor counterparties") should include("Role$Controls$.MODULE$")
      operands("vendor wallets first") shouldBe operands("vendor wallets second")
      operands("vendor wallets first") shouldBe operands("vendor wallets")
    }

    "name the operands before an argument read from a field of a call's result, whose receiver it cannot resolve" in {
      at("via field").map(_.operands).head should (startWith("L:this.gateway,") and include("Role$Wallets$.MODULE$"))
    }

    "keep the operands before a varargs array a call builds in place: a map of pairs as its last argument" in {
      // `Map("name" -> id) ++ Map(..)` builds Tuple2 arrays: the parse used to end there and lose the role before it
      def operands(what: String): String = at(what).map(_.operands).head
      operands("filtered controls") should include("Role$Controls$.MODULE$")
      operands("filtered wallets") should include("Role$Wallets$.MODULE$")
      operands("filtered first") should include("Role$Controls$.MODULE$")
      operands("filtered first") shouldBe operands("filtered second")
    }

    "name its entry, the adapter method its call runs, and the operands its call reads" in {
      at("port").map(_.entry) shouldBe Seq(s"$fixture.repo.ClockStamps#now")
      at("read").map(_.entry) shouldBe Seq(s"$fixture.repo.FileRows#find")
      at("read").map(_.operands) shouldBe Seq("L:this.rows,L:id")
    }

    "be none in an adapter or a pure decision" in {
      sites.map(_.method).filter(m => m.contains(".repo.") || m.contains("Decide")) shouldBe empty
    }

    "be none at all when every source is an adapter" in {
      MixedEffects.sites(sources, MixedEffects.Rules(adapters = Seq("**"), roots = Nil)) shouldBe empty
    }
  }

  "an effect site's row" should {
    "hold every column, the optional ones empty by default" in {
      MixedEffects.Site("a/B.scala", 4, "a.B#m", "a.B#m -> java.time.Clock#instant").row shouldBe
        "a/B.scala\t4\ta.B#m\ta.B#m -> java.time.Clock#instant\t\t\t\t\t\t\t"
      MixedEffects.Site(
        "a/B.scala", 4, "a.B#m", "a.B#m -> c.D#e", entry = "c.D#e", entryRole = MixedEffects.EntryRole.Stamping, task = "body",
        operands = "L3", dispatch = MixedEffects.Dispatch.Polymorphic, callee = "a/B.scala:9",
        branches = Seq(SiteBranches.Branch("a.B#m", 4, Set(6)))).row shouldBe
        s"a/B.scala\t4\ta.B#m\ta.B#m -> c.D#e\tc.D#e\tstamping\tbody\tL3\tpolymorphic\ta/B.scala:9\t${SiteBranches.Branch("a.B#m", 4, Set(6)).text}"
    }
  }

  "a construction site's row" should {
    "name its source, type, line, method and path to IO" in {
      MixedEffects.Construction("a.Foo", "a/Foo.scala", 3, "a.Foo#<init>", "a.Foo#<init> -> java.io.File#exists").row shouldBe
        "a/Foo.scala\ta.Foo\t3\ta.Foo#<init>\ta.Foo#<init> -> java.io.File#exists"
    }
  }

  "a touch" should {
    "be the clock or the environment touched directly outside an adapter, never an injected clock" in {
      DirectTouches.touches(sources, rules).map(t => t.line -> t.kind) shouldBe
        Seq(marked("direct clock") -> "clock", marked("environment") -> "environment")
    }

    "be none in an adapter (FileRows reads the clock) or a composition root" in {
      DirectTouches.touches(
        sources,
        MixedEffects.Rules(adapters = Seq("**/repo/**"), roots = Seq("**/Shapes.scala"))) shouldBe
        empty
    }

    "classify each call it names" in {
      rules.judge.touchOf("java.time.Instant#now()") shouldBe Some("clock")
      rules.judge.touchOf("java.time.Instant#now") shouldBe None
      rules.judge.touchOf("java.time.Clock#systemUTC") shouldBe Some("clock")
      rules.judge.touchOf("java.lang.ProcessBuilder#<init>") shouldBe Some("process")
      rules.judge.touchOf("java.lang.System#getenv") shouldBe Some("environment")
      rules.judge.touchOf("java.lang.System#nanoTime") shouldBe None
    }
  }

  "the effect rules table" should {
    "read the adapter and root globs" in {
      val read = MixedEffects.Rules.parse(
        Seq(
          "# a comment",
          "limit\tmixed-cyclomatic\t3\twhy",
          "adapter\t**/repo/**\tthe repositories, Quill statements",
          "root\t**/Main.scala\ta service's entry point, wiring"
        ))
      read.isAdapter("api/src/main/scala/org/example/api/repo/QuillX.scala") shouldBe true
      read.isAdapter("api/src/main/scala/org/example/api/X.scala") shouldBe false
      read.isRoot("mds/src/main/scala/org/example/mds/Main.scala") shouldBe true
    }

    "read the site rules it names, none by default, and refuse an unknown one" in {
      val adapter = "adapter\t**/repo/**\tthe repositories, Quill statements"
      MixedEffects.Rules.parse(Seq(adapter)).siteRules shouldBe empty
      MixedEffects.Rules
        .parse(Seq(adapter, "site-rule\ttyped-thunks\ta field's thunk is the one of its type, never the one beside it"))
        .siteRules shouldBe Set(MixedEffects.SiteRule.TypedThunks)
      an[IllegalArgumentException] should be thrownBy MixedEffects.Rules.parse(
        Seq(adapter, "site-rule\tevery-thunk\ta rule the library does not know of at all"))
    }

    "refuse a row without its reason, and a table naming no adapter" in {
      an[IllegalArgumentException] should be thrownBy MixedEffects.Rules.parse(Seq("adapter\t**/repo/**\tshort"))
      an[IllegalArgumentException] should be thrownBy MixedEffects.Rules.parse(
        Seq("root\t**/Main.scala\ta service's entry point, wiring"))
    }
  }

  "a driver call" should {
    "be IO when it runs a request, and a value when it builds one" in {
      rules.judge.isIo("io.getquill.context.ContextOperation$Single#execute") shouldBe true
      rules.judge.isIo("io.getquill.context.QueryExecution#apply") shouldBe false
      // a DynamicQuery's `ctx.run` (QuillOrdersRepo.getOpenOrders): no site yet, but an adapter running one does IO
      // of its own, so its clock read is its own stamp (lane r-rd: it counted as its callers' second read)
      rules.judge.isIo("io.getquill.context.RunDynamicExecution$#apply") shouldBe false
      rules.judge.runsDynamicQuery("io.getquill.context.RunDynamicExecution$#apply") shouldBe true
      rules.judge.isIo("sttp.client3.SttpBackend#send") shouldBe true
      rules.judge.isIo("sttp.client3.RequestT#header") shouldBe false
      rules.judge.isIo("org.slf4j.Logger#info") shouldBe false
      rules.judge.isIo("java.util.concurrent.Executor#execute") shouldBe false
    }
  }
}
