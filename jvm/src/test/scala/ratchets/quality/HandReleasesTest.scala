package ratchets.quality

import java.nio.charset.StandardCharsets
import java.nio.file.{Files, Path}

import org.scalatest.matchers.should.Matchers
import org.scalatest.wordspec.AnyWordSpec
import scala.jdk.CollectionConverters.*

/** Each counted shape beside its twin that must not count. */
class HandReleasesTest extends AnyWordSpec with Matchers {

  private def hits(body: String): Seq[SourceHits.Hit] =
    HandReleases.of(Seq("Example.scala" -> s"object Example {\n$body\n}"))

  private def released(body: String): Seq[String] = hits(body).map(_.written)

  /** A method's body: a local resource bound, used and released in `finally`. */
  private def method(release: String, bound: String = "val r = open()"): String =
    s"def f(p: Pool) = {\n $bound\n try use(r) finally $release\n }"

  "hand-release" should {
    "count each releasing member called on a local value" in {
      Seq("close", "shutdown", "shutdownNow", "terminate", "stop", "unbind", "disconnect", "destroy").foreach { verb =>
        released(method(s"r.$verb()")) shouldBe Seq(s"r.$verb")
      }
      released(method("r.close")) shouldBe Seq("r.close")
    }

    "leave a finally that releases nothing alone" in {
      released(method("counter.incrementAndGet()")) shouldBe empty
      released(method("r.unlock()", "val r = lock(); r.lock()")) shouldBe empty
      released(method("flag.set(false)")) shouldBe empty
      released(method("Span.current().end()")) shouldBe empty
      released("def f() = { val r = open(); try use(r) catch { case e: Exception => r.close() } }") shouldBe empty
      released("def f() = { val r = open(); use(r); r.close() }") shouldBe empty
    }

    "count braces and indentation syntax alike, a var, a pattern val, an outer block and a wider block" in {
      released("def f() =\n  val r = open()\n  try use(r)\n  finally\n    r.close()\n") shouldBe Seq("r.close")
      released(method("{ log(); r.close() }", "var r: Server = null")) shouldBe Seq("r.close")
      released("def f() = { val (r, s) = open(); try use(r) finally r.close() }") shouldBe Seq("r.close")
      released("def f() = { val r = open(); r.start(); guard { try use(r) finally r.close() } }") shouldBe Seq("r.close")
      released("def f() = { val r = open(); items.foreach { i => try use(i) finally r.close() } }") shouldBe Seq("r.close")
      released("def f() = { val r = open(); val n = try use(r) finally r.close(); n }") shouldBe Seq("r.close")
      released("class S { \"x\" in { val r = open(); try use(r) finally r.close() } }") shouldBe Seq("r.close")
    }

    "count a value bound in the body of an anonymous class, a test's `new Fixture`" in {
      released("class S { \"x\" in new Fixture { val r = open(); try use(r) finally r.close() } }") shouldBe Seq("r.close")
    }

    "leave a class's own value released by its constructor or by an anonymous class's method alone" in {
      released("class S { val r = open(); try use(r) finally r.close() }") shouldBe empty
      released("val a = new Closer { val r = open(); def run() = { val n = 1; try use(n) finally r.close() } }") shouldBe empty
    }

    "count what a lambda, a case or a for binds from a call made in the same expression" in {
      released("def f() = { Option(loader.stream(path)).foreach { in => try use(in) finally in.close() } }") shouldBe Seq("in.close")
      released("def f() = Try(open(path)).toOption.map { r => try use(r) finally r.close() }") shouldBe Seq("r.close")
      released("def f() = Chrome.start(path) match { case Some(c) => try use(c) finally c.close() }") shouldBe Seq("c.close")
      released("def f() = queue.watch(handler).foreach { h => try use(h) finally h.close() }") shouldBe Seq("h.close")
      released("def f() = for (r <- Option(open(path))) try use(r) finally r.close()") shouldBe Seq("r.close")
    }

    "leave what a lambda, a case or a for binds from a value that was already there" in {
      released("def f(p: Server) = Option(p).foreach { r => try use(r) finally r.close() }") shouldBe empty
      released("def f(p: Option[Server]) = p match { case Some(r) => try use(r) finally r.close() }") shouldBe empty
      released("def f(ps: Seq[Server]) = ps.foreach { r => try use(r) finally r.close() }") shouldBe empty
      released("def f() = loan(config) { r => try use(r) finally r.close() }") shouldBe empty
    }

    "follow a cast, a for-yield, a new and a value reached through a holder, a case in a finally" in {
      released(method("r.asInstanceOf[Server].close()")) shouldBe Seq("r.asInstanceOf[Server].close")
      released(method("r.as[Server].close()")) shouldBe Seq("r.as[Server].close")
      released("def f() = for (r <- Option(new Server)) yield try use(r) finally r.close()") shouldBe Seq("r.close")
      released("def f() = Option(new Server).foreach { r => try use(r) finally r.close() }") shouldBe Seq("r.close")
      released("def f() = Seq(new Server {}).foreach { r => try use(r) finally r.close() }") shouldBe Seq("r.close")
      released(method("r match { case Some(s) => s.close() }")) shouldBe Seq("s.close")
    }

    "leave a name a def of the method took back, and bindings nothing is in view for" in {
      released("def f() = { val r = open(); { def r = shared; val n = 1; try use(n) finally r.close() } }") shouldBe empty
      released("val handler: Server => Unit = r => try use(r) finally r.close()") shouldBe empty
      released("val handler: Option[Server] => Unit = { case Some(r) => try use(r) finally r.close() }") shouldBe empty
      released("def f() = { val g = 1; try use(g) finally \"x\".stop() }") shouldBe empty
      released("try use(1) finally r.close()") shouldBe empty
    }

    "leave a parameter's release to its owner" in {
      released("def f(r: Server) = { val n = 1; try use(r) finally r.close() }") shouldBe empty
      released("def f() = { withServer { r => try use(r) finally r.close() } }") shouldBe empty
      released("def f() = { opened { case Some(r) => try use(r) finally r.close() } }") shouldBe empty
      released("def f() = { for (r <- servers) try use(r) finally r.close() }") shouldBe empty
      released("def f() = { val r = open(); each { r => try use(r) finally r.close() } }") shouldBe empty
      released("def f() = { val r = open(); def g(r: Server) = try use(r) finally r.close(); g(r) }") shouldBe empty
    }

    "leave a field's release to its owner" in {
      released("class S { val r = open(); def f() = try use(r) finally r.close() }") shouldBe empty
      released("class S { val r = open(); def f() = { val n = 1; try use(n) finally this.r.close() } }") shouldBe empty
      released("def f() = { val n = 1; try use(n) finally registry.get(n).close() }") shouldBe empty
      released("def f() = { val r = open(); def g() = { val n = 1; try use(n) finally r.close() }; g() }") shouldBe empty
      released("def f() = try use(1) finally stop()") shouldBe empty
    }

    "count a local value's part, and a local reached through Option, a collection, foreach, for and a val" in {
      released(method("r.server.stop(0)")) shouldBe Seq("r.server.stop")
      released(method("r.foreach(_.close())", "var r = Option.empty[Server]")) shouldBe Seq("_.close")
      released(method("r.foreach(s => s.close())")) shouldBe Seq("s.close")
      released(method("Option(r).foreach(_.shutdown())")) shouldBe Seq("_.shutdown")
      released(method("Seq(other, r).foreach(_.close())")) shouldBe Seq("_.close")
      released(method("r.foreach { case (_, s) => s.close() }")) shouldBe Seq("s.close")
      released(method("for (s <- r) s.close()")) shouldBe Seq("s.close")
      released(method("{ val s = r; s.close() }")) shouldBe Seq("s.close")
      released(method("Await.result(r.terminate(), Wait)")) shouldBe Seq("r.terminate")
    }

    "leave the same shapes over what is not local alone" in {
      released(method("servers.foreach(_.close())")) shouldBe empty
      released(method("Option(p).foreach(s => s.close())")) shouldBe empty
      released(method("for (s <- servers) s.close()")) shouldBe empty
      released(method("{ val s = open(); s.close() }")) shouldBe empty
    }

    "count one a finally, however many it releases, the nested try in a finally included" in {
      released("def f() = { val r = open(); val s = open(); try use(r) finally { r.close(); s.close() } }") should have size 1
      released("def f() = { val r = open(); val s = open(); try use(r) finally try r.close() finally s.close() }") should have size 1
      released("def f() = { val r = open(); try { val s = open(); try use(s) finally s.close() } finally r.stop() }") should have size 2
    }

    "leave words in strings, comments and doc, and Using itself, alone" in {
      released("val a = \"try use(r) finally r.close()\"") shouldBe empty
      released("// val r = open(); try use(r) finally r.close()\n/** finally r.close() */\nval a = 1") shouldBe empty
      released("def f() = Using.resource(open())(use)") shouldBe empty
      released("def f() = Using.Manager { use => use(open()) }") shouldBe empty
    }

    "count a loan written by hand: Using.resource is the loan" in {
      released("def withServer[A](use: Server => A): A = { val r = open(); try use(r) finally r.close() }") shouldBe
        Seq("r.close")
    }

    "say where each is, with the remedy, and write the rows" in {
      val found = HandReleases.of(
        Seq("b/src/test/scala/B.scala" -> "object B {\n  def f() = {\n    val r = open()\n    try use(r)\n    finally r.close()\n  }\n}", "A.scala" -> "object A"))
      found.map(h => (h.path, h.line)) shouldBe Seq("b/src/test/scala/B.scala" -> 5)
      SourceHits.flooredRows(HandReleases.Kind, 2, found) shouldBe Seq(
        "scanned\thand-release-sources\t2",
        "limit\thand-release\t0",
        "hand-release\tb/src/test/scala/B.scala\t1")
      HandReleases.explained(found).head should (include("B.scala:5") and include("Using.resource"))
    }
  }

  private def put(path: Path, text: String): String = {
    Files.createDirectories(path.getParent)
    Files.write(path, text.getBytes(StandardCharsets.UTF_8))
    path.toString
  }

  /** The hand-release rows `QualityReport` writes for a repository of one test source, with these measure rules. */
  private def reported(measureRules: String): Seq[String] = {
    val root = Files.createTempDirectory("hand-release")
    put(root.resolve("quality/baselines/measure-rules.tsv"), measureRules)
    put(root.resolve("quality/baselines/effect-rules.tsv"), "limit\tmixed-cyclomatic\t1\n")
    put(
      root.resolve("app/src/test/scala/A.scala"),
      "object A { def f() = { val r = open(); try use(r) finally r.close() } }\n")
    put(root.resolve("app/src/main/scala/B.scala"), "object B\n")
    val rows = root.resolve("rows.tsv")
    val empty = put(root.resolve("empty.tsv"), "")
    // the report refuses a run with no effect site at all (its vacuity floor)
    val sites = put(root.resolve("sites.tsv"), "app/src/main/scala/B.scala\t1\tB.f\tfile\n")
    QualityReport.main(
      Array("--root", root.toString, "--rows", rows.toString, "--tasty-inputs", empty, "--effects", sites, "--touches", empty))
    Files.readAllLines(rows).asScala.toSeq.filter(_.contains("hand-release"))
  }

  "the quality report" should {
    "write no hand-release row for a consumer that did not ask" in {
      reported("") shouldBe empty
    }

    "write them, test sources included, for one that opted in" in {
      reported("opt-in\thand-release\tthe releases by hand are held in this repository\n") shouldBe Seq(
        "scanned\thand-release-sources\t2",
        "limit\thand-release\t0",
        "hand-release\tapp/src/test/scala/A.scala\t1")
    }
  }
}
