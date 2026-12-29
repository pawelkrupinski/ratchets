package ratchets.quality

import ratchets.TestRules
import java.nio.file.{Files, Path}

import org.scalatest.matchers.should.Matchers
import org.scalatest.wordspec.AnyWordSpec

/** A family of implementations, measured as one (ported from a consumer's spec, 2026-12-15): a clean family scores
  * low however large, its canned stubs and shared constructor shape no smell; a small one holding a repeated predicate,
  * a fake copying the production logic and a decorator bypassing its forwarding base scores high, each finding named,
  * its dominant component and top members said.
  */
class FamiliesTest extends AnyWordSpec with Matchers {

  private def measured(sources: FamilyTypes.Source*): Seq[Families.Health] =
    FamilyMeasure.measure(sources, _.map(s => s -> FamilyTypes.read(s, TestRules.knowledge.sql)))._1

  private def fetchOf(sources: FamilyTypes.Source*): Families.Health =
    measured(sources*).find(_.family.root.id == "tools.Fetch").get

  private def production(path: String, text: String) = FamilyTypes.Source(path, text, production = true)
  private def test(path: String, text: String) = FamilyTypes.Source(path, text, production = false)

  private val limits = Families.Limits.Default

  /** The overload predicate, copied: the same shape in every member that classifies (a consumer's fetch case). */
  private val overloaded =
    """  private def overloaded(error: Throwable): Boolean = error match {
      |    case e: java.io.IOException => e.getMessage.contains("429") || e.getMessage.contains("503")
      |    case e: java.util.concurrent.CompletionException => overloaded(e.getCause)
      |    case _ => false
      |  }
      |""".stripMargin

  private val port =
    """package tools
      |
      |trait Fetch {
      |  def get(url: String): String
      |}
      |
      |abstract class ForwardingFetch(delegate: Fetch) extends Fetch {
      |  def get(url: String): String = delegate.get(url)
      |}
      |""".stripMargin

  private val fetchSource = production("m/src/main/scala/tools/Fetch.scala", port)

  private def member(name: String, body: String, header: String = "extends Fetch") =
    s"package tools\n\nfinal class $name $header {\n$body}\n"

  "a family of distinct members" should {
    "score 0, its score frozen in a row of its own" in {
      val members =
        (1 to 5).map(n => production(s"M$n.scala", member(s"M$n", s"  def get(url: String): String = url.take($n)\n")))
      val health = measured(fetchSource +: members*)
      val fetch = health.find(_.family.root.id == "tools.Fetch").get
      fetch.members shouldBe 5
      fetch.score shouldBe 0
      Families.rows(health, limits).filter(_.contains("tools.Fetch")) shouldBe Seq("family\ttools.Fetch\t0")
    }
  }

  "a family with a repeated predicate, a fake copying it and a bypassing decorator" should {
    "score high, each finding named" in {
      val members = Seq(
        production(
          "m/src/main/scala/tools/Real.scala",
          member(
            "Real",
            "  def get(url: String): String = try url catch { case e: Throwable if overloaded(e) => \"\" }\n" + overloaded)
        ),
        production(
          "m/src/main/scala/tools/Retrying.scala",
          member(
            "Retrying",
            "  override def get(url: String): String = try super.get(url) catch { case e: Throwable if overloaded(e) => super.get(url) }\n" + overloaded,
            "(delegate: Fetch) extends ForwardingFetch(delegate)"
          )
        ),
        test(
          "m/src/test/scala/tools/CountingSpec.scala",
          member(
            "Counting",
            "  var calls = 0\n  def get(url: String): String = { calls += 1; if (overloaded(new RuntimeException)) \"\" else delegate.get(url) }\n" + overloaded,
            "(delegate: Fetch) extends Fetch"
          )
        ),
        production(
          "m/src/main/scala/tools/Fixed.scala",
          member("Fixed", "  def get(url: String): String = \"fixed\"\n")),
        test("m/src/test/scala/tools/Empty.scala", member("Empty", "  def get(url: String): String = \"\"\n"))
      )
      val health = measured(fetchSource +: members*)
      val fetch = health.find(_.family.root.id == "tools.Fetch").get
      fetch.concepts.map(_.name) shouldBe Seq("overloaded")
      fetch.conceptCount shouldBe 1 // one concept, however many members copy it
      fetch.forwardingBases.map(_.name) shouldBe Seq("ForwardingFetch")
      fetch.bypassing.map(_.name) shouldBe Seq("Counting")
      fetch.drifting.flatMap(_.fakes.map(_.name)).distinct shouldBe Seq("Counting")
      fetch.scenario shouldBe 1 // Empty: a canned answer
      fetch.judged shouldBe 4
      fetch.score should be > limits.score
      fetch.dominant shouldBe Some("family-drift")
      val rows = Families.rows(health, limits)
      rows should contain(s"family\ttools.Fetch\t${fetch.score}")
      rows should contain allOf (
        "family-concepts\ttools.Fetch\t1",
        "family-bypass\ttools.Fetch\t1",
        s"family-drift\ttools.Fetch\t${fetch.drift}"
      )
      val explained = FamilyReport.explained(health, limits)
      explained.exists(
        _.startsWith("family\ttools.Fetch\tbypass\tm/src/test/scala/tools/CountingSpec.scala:")) shouldBe true
      explained.exists(l =>
        l.startsWith("family\ttools.Fetch\tconcept\t") && l.endsWith("overloaded in 3 members")) shouldBe true
      explained.exists(l => l.startsWith("family\ttools.Fetch\tdominant\t") && l.contains("drift: ")) shouldBe true
      explained.find(_.startsWith("family\ttools.Fetch\tcontributor\t")).exists(_.contains("Counting (test)")) shouldBe
        true
      FamilyReport.report(health, limits, shown = 10).mkString("\n") should include("| drift |")
    }
  }

  /** A production member of the big clean family: its own constructor shape and a body of its own (`n` makes it
    * distinct).
    */
  private def scraper(n: Int) =
    production(
      s"S$n.scala",
      member(
        s"S$n",
        s"  def get(url: String): String = url.drop($n).take(${n * 7}).reverse\n",
        "(source: java.net.URI, origin: String, venue: String, clock: () => java.time.Instant) extends Fetch"
      )
    )

  /** A spec's stub: one canned answer, the same shape in every spec. */
  private def stub(n: Int) =
    test(
      s"Stub${n}Spec.scala",
      member(
        s"Stub$n",
        "  def get(url: String): String = \"<html><body>canned listing page</body></html>\"\n  def more: Seq[String] = Seq(\"a\", \"b\", \"c\", \"d\", \"e\", \"f\")\n"
      )
    )

  "a big clean family -- many members sharing a constructor header, many canned stubs of one shape --" should {
    "score low" in {
      val health = measured(fetchSource +: ((1 to 40).map(scraper) ++ (1 to 20).map(stub))*)
      val fetch = health.find(_.family.root.id == "tools.Fetch").get
      fetch.members shouldBe 60
      fetch.scenario shouldBe 20
      fetch.clones shouldBe empty // the shared header and the canned stubs hold no logic
      fetch.score should be <= limits.score
      Families.rows(health, limits).filter(_.contains("tools.Fetch")) shouldBe Seq(
        s"family\ttools.Fetch\t${fetch.score}")
    }
  }

  "a family doubled with the same mix of members" should {
    "keep its score: the score is a density" in {
      def family(copies: Int) = {
        val pairs = (1 to copies).flatMap { k =>
          // each pair its own predicate: other constants throughout, so the pairs share no clone with each other
          val predicate =
            s"  private def busy$k(code: Int): Boolean = code == ${420 + k} || code == ${500 + k} || code == ${510 + k} || (code >= ${520 + k} && code <= ${530 + k})\n"
          Seq(
            production(
              s"P${k}a.scala",
              member(s"P${k}a", s"  def get(url: String): String = if (busy$k(url.length)) \"\" else url\n$predicate")),
            production(
              s"P${k}b.scala",
              member(s"P${k}b", s"  def get(url: String): String = if (busy$k(url.size)) url else \"\"\n$predicate"))
          ) ++ (1 to 8).map(n =>
            production(
              s"Q$k$n.scala",
              member(s"Q$k$n", s"  def get(url: String): String = url.take(${k * 100 + n})\n")))
        }
        fetchOf(fetchSource +: pairs*)
      }
      val (single, double) = (family(1), family(2))
      double.members shouldBe 2 * single.members
      double.smell shouldBe 2 * single.smell
      double.score shouldBe single.score
    }
  }

  "a small family with one copied predicate and a fake re-implementing it" should {
    "score high" in {
      val fetch = fetchOf(
        fetchSource,
        production(
          "m/src/main/scala/tools/A.scala",
          member(
            "A",
            "  def get(url: String): String = if (overloaded(new RuntimeException(url))) \"\" else url\n" + overloaded)
        ),
        production(
          "m/src/main/scala/tools/B.scala",
          member(
            "B",
            "  def get(url: String): String = if (overloaded(new IllegalStateException(url))) url else \"\"\n" + overloaded)
        ),
        production("m/src/main/scala/tools/C.scala", member("C", "  def get(url: String): String = url.reverse\n")),
        production("m/src/main/scala/tools/D.scala", member("D", "  def get(url: String): String = url.trim\n")),
        test(
          "m/src/test/scala/tools/FakeSpec.scala",
          member(
            "Fake",
            "  def get(url: String): String = if (overloaded(new Exception)) \"busy\" else url\n" + overloaded)
        )
      )
      fetch.drift should be >= 1
      fetch.score should be > limits.score
    }
  }

  "a family migrating onto a forwarding base it just gained" should {
    "not pass the limit on bypass alone: bypass is a share" in {
      val wrappers = (1 to 6).map(n =>
        production(
          s"W$n.scala",
          member(
            s"W$n",
            s"  def get(url: String): String = delegate.get(url).take($n)\n",
            "(delegate: Fetch) extends Fetch")))
      val fetch = fetchOf(fetchSource +: wrappers*)
      fetch.bypassing.size shouldBe 6
      fetch.bypassShare shouldBe 1.0
      fetch.score should be <= limits.score
      val lower = Families.Limits(minimum = 5, minimumCloned = 3, score = 5)
      FamilyReport.pastLines(Seq(fetch), lower) shouldBe Seq(
        "family tools.Fetch past 5 (rows: family 20, family-bypass 6): bypass: 6 of 6 wrapping members bypass ForwardingFetch (W1, W2); " +
          "fix first: W1 W1.scala:3 (2), W2 W2.scala:3 (2), W3 W3.scala:3 (2)")
    }
  }

  "a stub of canned answers" should {
    def isScenario(body: String) =
      FamilyTypes
        .read(test("m/src/test/scala/tools/X.scala", member("X", body)), TestRules.knowledge.sql)
        .toOption
        .get
        .find(_.name == "X")
        .get
        .scenario
    "be scenario data" in {
      isScenario("  def get(url: String): String = ???\n") shouldBe true
      isScenario(
        "  def get(url: String): String = \"canned\"\n  val pages = Map(\"a\" -> Seq(1, 2), \"b\" -> Nil)\n") shouldBe
        true
    }
    "not be scenario data once it holds a branch or a computation" in {
      isScenario("  def get(url: String): String = if (url.isEmpty) \"\" else url\n") shouldBe false
      isScenario("  def get(url: String): String = url + \"/\"\n") shouldBe false
    }
  }

  "two members sharing a block of 30 tokens" should {
    "be a clone between members, a fake's a drift" in {
      val block =
        "    val parts = url.split('/').toList.filter(p => p.nonEmpty && p != \"..\").map(_.trim.toLowerCase(java.util.Locale.ROOT)).distinct.sorted.mkString(\"|\")\n"
      val members = (1 to 3).map(n =>
        production(
          s"C$n.scala",
          member(s"C$n", s"  def get(url: String): String = {\n$block    parts.take($n)\n  }\n"))) :+
        test(
          "m/src/test/scala/tools/Copy.scala",
          member("Copy", s"  def get(url: String): String = {\n$block    parts\n  }\n"))
      val fetch = fetchOf(fetchSource +: members*)
      fetch.clones should not be empty
      fetch.drift should be >= 1
    }
  }

  "a block every member shares that holds no logic" should {
    "be no clone: the family's shape, not a copy" in {
      val header =
        "    val parts = url.split('/').toList.map(_.trim).map(_.toLowerCase(java.util.Locale.ROOT)).distinct.sorted.mkString(\"|\")\n"
      val members = (1 to 4).map(n =>
        production(
          s"H$n.scala",
          member(s"H$n", s"  def get(url: String): String = {\n$header    parts.take($n)\n  }\n")))
      fetchOf(fetchSource +: members*).clones shouldBe empty
    }
  }

  /** A repository and its in-memory twin (FailedVendorTransfers' recordPolled, lane qm1): the line before the shared
    * signature holds logic in both and ends in the same `)`, so CPD's run starts there.
    */
  private def twins(productionBody: String, fakeBody: String): Families.Health = {
    val signature =
      """  def record(
        |      id: String,
        |      expectedState: String,
        |      expectedTransaction: String,
        |      state: String,
        |      status: Option[String],
        |      hash: Option[String],
        |      reason: Option[String]
        |  ): String =
        |""".stripMargin
    val get = "  def get(url: String): String = url\n\n"
    fetchOf(
      fetchSource,
      production(
        "m/src/main/scala/tools/QuillRecords.scala",
        member("QuillRecords", s"$get  def ready(row: String): Boolean = (row.length > 3)\n\n$signature$productionBody")
      ),
      test(
        "m/src/test/scala/tools/InMemRecords.scala",
        member(
          "InMemRecords",
          s"$get  def blank(row: String): Boolean = (row.isEmpty || row.isBlank)\n\n$signature$fakeBody")
      )
    )
  }

  "a signature two members share, their bodies different" should {
    "be no clone and no drift, also where the copied run starts on a line holding logic" in {
      val fetch = twins(productionBody = "    id + state\n", fakeBody = "    s\"$id/$state\"\n")
      fetch.clones shouldBe empty
      fetch.drift shouldBe 0
    }
    "be a clone once the bodies share their logic too" in {
      val fetch = twins(
        productionBody = "    id + state + expectedState + expectedTransaction\n",
        fakeBody = "    id + state + expectedState + expectedTransaction\n")
      fetch.clones should not be empty
      fetch.drift shouldBe 1
    }
  }

  "a registry" should {
    "be no family: its members hold values, not behaviour" in {
      val roster = "package models\n\ntrait Venue {\n  def name: String\n}\n" +
        (1 to 6).map(n => s"object V$n extends Venue { val name = \"v$n\" }\n").mkString
      measured(production("m/src/main/scala/models/Venue.scala", roster)).map(_.family.root.id) should not contain
        "models.Venue"
    }
  }

  "one set of members under several roots" should {
    "be one family" in {
      val roots = "package q\n\ntrait Consumer { def take(): Int }\ntrait Producer { def put(n: Int): Unit }\n" +
        (1 to 5)
          .map(n =>
            s"final class Q$n extends Consumer with Producer { def take(): Int = $n; def put(n: Int): Unit = () }\n")
          .mkString
      measured(production("m/src/main/scala/q/Queues.scala", roots)).map(_.family.root.id) shouldBe Seq("q.Consumer")
    }
  }

  "a parent named like a companion object" should {
    "resolve to the trait, never the object" in {
      val text = "package p\n\ntrait Scraper { def run(): Int }\nobject Scraper { val none = 0 }\n" +
        (1 to 5).map(n => s"final class S$n extends Scraper { def run(): Int = $n }\n").mkString
      measured(production("m/src/main/scala/p/Scraper.scala", text))
        .find(_.family.root.id == "p.Scraper")
        .map(_.members) shouldBe Some(5)
    }
  }

  "a sub-abstraction" should {
    "fold into the topmost abstraction's family, as one of its bases" in {
      val text = "package p\n\ntrait Port { def get(): Int }\ntrait GetOnly extends Port { def only: Int }\n" +
        (1 to 5).map(n => s"final class G$n extends GetOnly { def get(): Int = $n; def only: Int = $n }\n").mkString
      val health = measured(production("m/src/main/scala/p/Port.scala", text))
      health.map(_.family.root.id) shouldBe Seq("p.Port")
      health.head.family.bases.map(_.name) shouldBe Seq("GetOnly")
    }
  }

  // core's own cases: one name over unlike bodies, Scala 3 givens, a sealed hierarchy, a parent from another package

  "helpers of one name whose bodies are unlike" should {
    "be no concept: the name alone is no copy" in {
      val bodies = Seq(
        "if (url.startsWith(\"https\")) url.drop(8).split('/').headOption.getOrElse(\"\") else url.toUpperCase",
        "url.length * 31 + url.count(_ == '/') - (if (url.endsWith(\".html\")) 7 else 3) * url.indexOf('?')",
        "url.toSeq.sliding(2).map(_.mkString).filter(_.forall(_.isLetter)).toSeq.distinct.sorted.mkString(\"+\")",
        "url.reverse.zipWithIndex.collect { case (c, i) if i % 3 == 0 => c.toInt }.sum.toString",
        "Option(url).filter(_.nonEmpty).map(u => u.substring(0, math.min(9, u.length))).fold(\"none\")(_.trim)"
      )
      val members = bodies.zipWithIndex.map((body, n) =>
        production(
          s"K$n.scala",
          member(
            s"K$n",
            s"  def get(url: String): String = key(url)\n  private def key(url: String): String = $body\n")))
      fetchOf(fetchSource +: members*).concepts shouldBe empty
    }
  }

  "a clone between members of two families" should {
    "be counted once, in the family holding the most of its copies, a tie to the root first by name" in {
      val block =
        "    val parts = key.split('/').toList.filter(p => p.nonEmpty && p != \"..\").map(_.trim.toLowerCase(java.util.Locale.ROOT)).distinct.sorted.mkString(\"|\")\n"
      val roots =
        "package p\n\ntrait Reads { def read(key: String): String }\ntrait Writes { def write(key: String): Unit }\n"
      def both(n: Int) =
        s"final class Both$n extends Reads with Writes {\n  def read(key: String): String = {\n$block    parts.take($n)\n  }\n" +
          "  def write(key: String): Unit = ()\n}\n"
      val text = roots + both(1) + both(2) +
        (1 to 4)
          .map(n => s"final class Reader$n extends Reads { def read(key: String): String = key.take($n) }\n")
          .mkString +
        (1 to 4)
          .map(n => s"final class Writer$n extends Writes { def write(key: String): Unit = println(key.drop($n)) }\n")
          .mkString
      val health = measured(production("m/src/main/scala/p/Both.scala", text))
      health.map(_.family.root.id) shouldBe Seq("p.Reads", "p.Writes")
      health.map(h => h.family.root.id -> h.cloneCount) shouldBe Seq("p.Reads" -> 1, "p.Writes" -> 0)
    }
  }

  /** The e-mail checks every notification test repeats: a secondary check, or (marked) the point of the test. */
  private val emailChecks =
    """    email("from") shouldBe "noreply@example.org"
      |    email("name") shouldBe "Acme"
      |    email("to") shouldBe "client@example.com, operations@example.com"
      |    email("subject").contains("Refund") shouldBe true
      |    email("body").length should be > 40
      |""".stripMargin

  /** A family of notification checks: `bodyOf(n)` is member n's `check`, its own first line making it distinct. */
  private def notificationFamily(production: Boolean, bodyOf: Int => String): Families.Health = {
    val root = FamilyTypes.Source(
      "m/src/test/scala/tools/Notified.scala",
      "package tools\n\ntrait Notified {\n  def check(email: Map[String, String]): Unit\n}\n",
      production)
    val members = (1 to 4).map(n =>
      FamilyTypes.Source(
        s"m/src/test/scala/tools/N${n}Test.scala",
        s"package tools\n\nfinal class N$n extends Notified {\n  def check(email: Map[String, String]): Unit = {\n" +
          s"    val sent = email.size + $n\n${bodyOf(n)}  }\n}\n",
        production
      ))
    measured(root +: members*).find(_.family.root.id == "tools.Notified").get
  }

  "assertions every member repeats outside the point of its test" should {
    "be a clone between members: a secondary check may be extracted" in {
      notificationFamily(production = false, _ => emailChecks).clones should not be empty
    }
  }

  "assertions marked as the point of a test" should {
    "be no clone: the point stays inline in every test" in {
      // without the marker, the shared step and the first shared assertion are one run of 30 tokens and more; each
      // test's point then ends in a check of its own
      val step = "    val parts = email.values.toList.filter(p => p.nonEmpty).map(_.trim).sorted\n"
      def point(n: Int) =
        s"    thePoint {\n      email(\"from\") shouldBe \"noreply@example.org\"\n      parts.take($n) should have size $n\n    }\n"
      notificationFamily(production = false, n => step + point(n)).clones shouldBe empty
      notificationFamily(production = false, n => step + point(n).replace("thePoint {", "locally {")).clones should
        not be empty
    }
    "still count where it copies another test's marked block: a point two tests make alike" in {
      val health = notificationFamily(production = false, _ => s"    thePoint {\n$emailChecks    }\n")
      health.clones should not be empty
      health.clones.flatMap(_.members).distinct should have size 4
    }
    "still count where a member's two marked blocks each copy another's: the lines of both are kept" in {
      val sizes =
        """    email("subject").length should be > 3
          |    email("subject").contains("Refund") shouldBe true
          |    email("body").length should be > 40
          |    email("body").contains("Dear client") shouldBe true
          |    email("body").contains("Refund") shouldBe true
          |""".stripMargin
      val health = notificationFamily(production = false, _ => s"    thePoint {\n$emailChecks    }\n    thePoint {\n$sizes    }\n")
      health.clones should not be empty
      health.clones.flatMap(_.members).distinct should have size 4
    }
    "still count a step written inside the marker, so it hides no copied code" in {
      val step =
        "    val parts = email.values.toList.filter(p => p.nonEmpty && p != \"..\").map(_.trim.toLowerCase(java.util.Locale.ROOT)).distinct.sorted.mkString(\"|\")\n"
      notificationFamily(
        production = false,
        _ => s"    thePoint {\n$step$emailChecks    }\n").clones should not be empty
    }
  }

  "the point marker in a production member" should {
    "have no effect: production code has no test point" in {
      notificationFamily(production = true, _ => s"    thePoint {\n$emailChecks    }\n").clones should not be empty
    }
  }

  "a named given implementing the abstraction" should {
    "be a member, as an object is" in {
      val text = "package p\n\ntrait Codec { def encode(n: Int): String }\n" +
        (1 to 5).map(n => s"given Codec$n: Codec with { def encode(n: Int): String = n.toString * $n }\n").mkString
      measured(production("m/src/main/scala/p/Codec.scala", text))
        .find(_.family.root.id == "p.Codec")
        .map(_.family.members.map(_.name)) shouldBe Some((1 to 5).map(n => s"Codec$n"))
    }
  }

  "a sealed trait" should {
    "be no family: a closed data shape" in {
      val text = "package p\n\nsealed trait Outcome { def code: Int }\n" +
        (1 to 6).map(n => s"final class O$n extends Outcome { def code: Int = $n + 1 }\n").mkString
      measured(production("m/src/main/scala/p/Outcome.scala", text)).map(
        _.family.root.id) should not contain "p.Outcome"
    }
  }

  "a parent named in another package" should {
    "resolve through the source's import" in {
      val sender = production("m/src/main/scala/a/Sender.scala", "package a\n\ntrait Sender { def send(): Int }\n")
      val members = (1 to 5).map(n =>
        production(
          s"m/src/main/scala/b/S$n.scala",
          s"package b\n\nimport a.Sender\n\nfinal class S$n extends Sender { def send(): Int = $n }\n"))
      measured(sender +: members*).find(_.family.root.id == "a.Sender").map(_.members) shouldBe Some(5)
    }
  }

  "the sources" should {
    "be the production Scala, then every test tree's and common_test's" in {
      val root: Path = Files.createTempDirectory("families")
      Seq(
        "api/src/main/scala/A.scala",
        "api/src/test/scala/BTest.scala",
        "common_test/src/main/scala/C.scala",
        "quality/src/main/scala/Q.scala"
      ).foreach { p =>
        Files.createDirectories(root.resolve(p).getParent)
        Files.writeString(root.resolve(p), "object X\n")
      }
      FamilyMeasure.sources(root, TestRules.Everything).map(s => s.path -> s.production) shouldBe Seq(
        "api/src/main/scala/A.scala" -> true,
        "api/src/test/scala/BTest.scala" -> false,
        "common_test/src/main/scala/C.scala" -> false
      )
    }
  }

  "a stub nested in a member of the family" should {
    "be read as part of that member, never twice: no clone of its logic with itself" in {
      val stub =
        """  def get(url: String): String = {
          |    val stub = new Fetch {
          |      def get(inner: String): String =
          |        if (inner.isEmpty) "empty" else if (inner.length > 3) inner.take(3) else inner match {
          |          case "x" => "y"
          |          case "z" => "w"
          |          case other => other.reverse.toUpperCase.trim.toLowerCase.drop(1).take(2).padTo(3, 'a').mkString
          |        }
          |    }
          |    stub.get(url)
          |  }
          |""".stripMargin
      val health = fetchOf(
        fetchSource,
        production("m/src/main/scala/tools/Real.scala", member("Real", stub)),
        production("m/src/main/scala/tools/Plain.scala", member("Plain", "  def get(url: String): String = url\n")))
      health.members shouldBe 3
      health.clones shouldBe empty
    }
  }

  "a source scalameta cannot read" should {
    "be left out of the families and named by its error" in {
      val (healths, unread) = FamilyMeasure.measure(Seq(fetchSource), _.map(s => s -> Left("Bad.scala: no parse")))
      healths shouldBe empty
      unread shouldBe Seq("Bad.scala: no parse")
    }
  }
}
