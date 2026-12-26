package ratchets.quality

import org.scalatest.matchers.should.Matchers
import org.scalatest.wordspec.AnyWordSpec
import ratchets.TestRules
import ratchets.quality.Families.Health
import ratchets.quality.FamilyTypes.{OverLimit, Source}

/** The words the family report says behind each dominant component: the clones, the repeated helpers, the methods past a limit,
  * and a family with no smell; a member read as a reader names it.
  */
class FamilyReportTest extends AnyWordSpec with Matchers {

  private val fetchSource = Source(
    "m/src/main/scala/tools/Fetch.scala",
    "package tools\n\ntrait Fetch {\n  def get(url: String): String\n}\n",
    production = true)

  private def member(name: String, body: String): Source =
    Source(s"m/src/main/scala/tools/$name.scala", s"package tools\n\nfinal class $name extends Fetch {\n$body}\n", production = true)

  private def fetchOf(members: Source*): Health =
    FamilyMeasure
      .measure(fetchSource +: members, _.map(s => s -> FamilyTypes.read(s, TestRules.knowledge.sql)))
      ._1
      .find(_.family.root.id == "tools.Fetch")
      .get

  private val predicate =
    "  private def busy(code: Int): Boolean = code == 429 || code == 503 || code == 502 || (code >= 520 && code <= 530)\n"

  private val block =
    "    val parts = url.split('/').toList.filter(p => p.nonEmpty && p != \"..\").map(_.trim.toLowerCase(java.util.Locale.ROOT)).distinct.sorted.mkString(\"|\")\n"

  private val clean = (1 to 5).map(n => member(s"M$n", s"  def get(url: String): String = url.take($n)\n"))

  "a family without a smell" should {
    "say so" in {
      val health = fetchOf(clean*)
      health.dominant shouldBe None
      FamilyReport.why(health) shouldBe "no smell"
    }
  }

  "a family whose members share a block of logic" should {
    "say its largest clones" in {
      val health = fetchOf(
        (1 to 5).map(n => member(s"C$n", s"  def get(url: String): String = {\n$block    parts.take($n)\n  }\n"))*)
      health.dominant shouldBe Some("family-clones")
      FamilyReport.why(health) should fullyMatch regex """1 clones holding logic among 5 judged members \(\d+ tokens x5\)"""
    }
  }

  "a family whose members repeat a helper" should {
    "say the helper and how many members hold it" in {
      // the copied helper is also a clone of the members; a tie goes to the clones, so the report reads the concepts alone
      val health = fetchOf((1 to 5).map { n =>
        member(s"H$n", s"  def get(url: String): String = if (busy(url.length + $n)) url.take($n) else url.drop($n)\n$predicate")
      }*)
      health.concepts.map(_.name) shouldBe Seq("busy")
      FamilyReport.why(health.copy(clones = Nil)) should include("1 helpers repeated across members (busy x5)")
    }
  }

  "a family with members past a limit" should {
    "say the first two and how many there are" in {
      val base = fetchOf(clean*)
      val Seq(first, second, third) = base.family.members.take(3)
      val health = base.copy(overLimit = Seq(
        first -> OverLimit("get", 4, "cognitive 12"),
        second -> OverLimit("get", 5, "cyclomatic 11"),
        third -> OverLimit("get", 6, "method-lines 60")))
      health.dominant shouldBe Some("family-over-limit")
      FamilyReport.why(health) shouldBe "3 methods past a limit (M1.get cognitive 12, M2.get cyclomatic 11)"
    }
  }

  "a member's label" should {
    "be its name, an anonymous one by its parents, file and line" in {
      val named = fetchOf(clean*).family.members.head
      FamilyReport.label(named) shouldBe "M1"
      FamilyReport.label(named.copy(name = "", parents = Seq("Fetch", "Closeable"), path = "m/src/Anon.scala", startLine = 9)) shouldBe
        "new Fetch with Closeable@Anon.scala:9"
    }
  }

  "a family's branches" should {
    "be measured under each base, the largest first" in {
      val text = "package p\n\ntrait Port { def get(): Int }\ntrait GetOnly extends Port { def only: Int }\n" +
        (1 to 6).map(n => s"final class G$n extends GetOnly { def get(): Int = $n; def only: Int = $n }\n").mkString
      val source = Source("m/src/main/scala/p/Port.scala", text, production = true)
      val health = FamilyMeasure.measure(Seq(source), _.map(s => s -> FamilyTypes.read(s, TestRules.knowledge.sql)))._1.head
      val branches = FamilyReport.breakdown(health, 5)
      branches.map(_.family.root.name) shouldBe Seq("GetOnly")
      branches.map(_.members) shouldBe Seq(6)
      FamilyReport.breakdown(health, 7) shouldBe empty
    }
  }

  "the report of a family past the score limit" should {
    val limits = Families.Limits(minimum = 5, minimumCloned = 3, score = 0)
    val cloned = fetchOf(
      (1 to 5).map(n => member(s"C$n", s"  def get(url: String): String = {\n$block    parts.take($n)\n  }\n"))*)
    val tokens = cloned.clones.head.tokens
    val top = "C1 m/src/main/scala/tools/C1.scala:3 (2), C2 m/src/main/scala/tools/C2.scala:3 (2), C3 m/src/main/scala/tools/C3.scala:3 (2)"

    "say its rows, its dominant component, why and what to fix first, one line a family past the limit" in {
      FamilyReport.pastLines(Seq(cloned), limits) shouldBe Seq(
        "family tools.Fetch past 0 (rows: family 20, family-clones 1): " +
          s"clones: 1 clones holding logic among 5 judged members ($tokens tokens x5); fix first: $top")
      FamilyReport.pastLines(Seq(cloned), limits.copy(score = 20)) shouldBe empty
    }

    "tabulate each measured family with its counts, dominant component and top members" in {
      val lines = FamilyReport.report(Seq(cloned), limits, FamilyReport.Shown)
      lines should contain("1 families of 5+ members (3+ when two share a clone); 1 past the score limit 0.")
      lines.last shouldBe "| `tools.Fetch` | 20 | 2 | 5 (5/5/0) | 1 | 0 | 0 | 0 | 0 | clones | " +
        s"1 clones holding logic among 5 judged members ($tokens tokens x5) | C1 2, C2 2, C3 2 |"
      FamilyReport.report(Seq(cloned), limits, 0).last should startWith("|---|")
    }

    "explain the score, the dominant component, the contributors, the members and each clone" in {
      val lines = FamilyReport.explained(Seq(cloned), limits)
      lines.head shouldBe "family\ttools.Fetch\tscore\tm/src/main/scala/tools/Fetch.scala:3\t20: smell 2 over 5 judged of 5 " +
        "members (5 production, 0 scenario-data stubs), bypass 0 of 0 wrappers; bypass 0, clones 20, concepts 0, over-limit 0, drift 0"
      lines(1) shouldBe "family\ttools.Fetch\tdominant\tm/src/main/scala/tools/Fetch.scala:3\tclones: " +
        s"1 clones holding logic among 5 judged members ($tokens tokens x5)"
      lines(2) shouldBe "family\ttools.Fetch\tcontributor\tm/src/main/scala/tools/C1.scala:3\tC1 (production): 2 points"
      lines.count(_.startsWith("family\ttools.Fetch\tmember\t")) shouldBe 5
      lines.last shouldBe "family\ttools.Fetch\tclone\t" +
        (1 to 5).map(n => s"m/src/main/scala/tools/C$n.scala:3-6").mkString(" ") + s"\t$tokens tokens over 5 members"
    }

    "explain a family's methods past a limit, a test member as a test and a scenario stub as scenario data" in {
      val base = fetchOf(clean*)
      val Seq(first, second, third) = base.family.members.take(3)
      val health = base.copy(overLimit = Seq(
        first -> OverLimit("get", 4, "cognitive 12"),
        second.copy(origin = FamilyTypes.Origin.Test) -> OverLimit("get", 7, "cyclomatic 11"),
        third.copy(origin = FamilyTypes.Origin.Test, logic = Seq(FamilyTypes.Place(4, 1))) -> OverLimit("get", 9, "method-lines 60")))
      val lines = FamilyReport.explained(Seq(health), Families.Limits(minimum = 5, minimumCloned = 3, score = 0))
      lines should contain("family\ttools.Fetch\tover-limit\tm/src/main/scala/tools/M1.scala:4\tM1.get: cognitive 12")
      lines should contain("family\ttools.Fetch\tover-limit\tm/src/main/scala/tools/M2.scala:7\tM2.get: cyclomatic 11")
      lines should contain("family\ttools.Fetch\tcontributor\tm/src/main/scala/tools/M2.scala:3\tM2 (test, scenario data): 1 points")
      lines should contain("family\ttools.Fetch\tcontributor\tm/src/main/scala/tools/M3.scala:3\tM3 (test): 1 points")
      lines should contain("family\ttools.Fetch\tdominant\tm/src/main/scala/tools/Fetch.scala:3\tover-limit: " +
        "3 methods past a limit (M1.get cognitive 12, M2.get cyclomatic 11)")
    }

    "explain each branch of a big family under its own base" in {
      val text = "package p\n\ntrait Port { def get(): Int }\ntrait GetOnly extends Port { def only: Int }\n" +
        (1 to 6).map(n => s"final class G$n extends GetOnly { def get(): Int = $n; def only: Int = $n }\n").mkString
      val source = Source("m/src/main/scala/p/Port.scala", text, production = true)
      val health = FamilyMeasure.measure(Seq(source), _.map(s => s -> FamilyTypes.read(s, TestRules.knowledge.sql)))._1.head
      val lines = FamilyReport.explained(Seq(health), Families.Limits(minimum = 5, minimumCloned = 3, score = 0))
      lines should contain("family\tp.Port\tbranch\tm/src/main/scala/p/Port.scala:4\tGetOnly: score 0, smell 0 over 6 judged of 6 members; no smell")
      lines should contain("family\tp.Port\tbase\tm/src/main/scala/p/Port.scala:4\tp.GetOnly")
    }
  }

  "a family with several clones, repeated helpers and branches" should {
    val limits = Families.Limits(minimum = 5, minimumCloned = 3, score = 0)

    "say the largest two clones first, the most repeated helpers first, and rank the branches by size" in {
      val cloned = fetchOf(
        (1 to 5).map(n => member(s"C$n", s"  def get(url: String): String = {\n$block    parts.take($n)\n  }\n"))*)
      val smaller = cloned.clones.head.copy(tokens = cloned.clones.head.tokens - 10, copies = cloned.clones.head.copies.take(3))
      val larger = cloned.clones.head.copy(tokens = cloned.clones.head.tokens + 10)
      FamilyReport.why(cloned.copy(clones = Seq(smaller, larger))) shouldBe
        s"2 clones holding logic among 5 judged members (${larger.tokens} tokens x5, ${smaller.tokens} tokens x3)"
      val tied = cloned.clones.head.copy(tokens = cloned.clones.head.tokens + 1)
      FamilyReport.why(cloned.copy(clones = Seq(cloned.clones.head, tied))) should include(s"(${tied.tokens} tokens x5, ${cloned.clones.head.tokens} tokens x5)")
    }

    "say the repeated helpers by the members holding them, then by name" in {
      val repeated = fetchOf((1 to 5).map { n =>
        member(s"H$n", s"  def get(url: String): String = if (busy(url.length + $n)) url.take($n) else url.drop($n)\n$predicate")
      }*)
      val first = repeated.concepts.head
      val other = first.copy(name = "alpha", copies = first.copies.take(2))
      val same = first.copy(name = "aardvark")
      FamilyReport.why(repeated.copy(clones = Nil, concepts = Seq(first, other))) should include("(busy x5, alpha x2)")
      FamilyReport.why(repeated.copy(clones = Nil, concepts = Seq(first, same))) should include("(aardvark x5, busy x5)")
    }

    "explain the dominant component of a branch, and list the larger branch first" in {
      val text = "package p\n\ntrait Port { def get(): Int }\ntrait GetOnly extends Port { def only: Int }\ntrait PutOnly extends Port { def put: Int }\n" +
        (1 to 6).map(n => s"final class G$n extends GetOnly {\n  def get(): Int = {\n    $block  $n\n  }\n  def only: Int = $n\n}\n").mkString +
        (1 to 5).map(n => s"final class P$n extends PutOnly { def get(): Int = $n; def put: Int = $n }\n").mkString
      val source = Source("m/src/main/scala/p/Port.scala", text, production = true)
      val health = FamilyMeasure.measure(Seq(source), _.map(s => s -> FamilyTypes.read(s, TestRules.knowledge.sql)))._1.find(_.family.root.id == "p.Port").get
      FamilyReport.breakdown(health, 5).map(b => b.family.root.name -> b.members) shouldBe Seq("GetOnly" -> 6, "PutOnly" -> 5)
      val branches = FamilyReport.explained(Seq(health), limits).filter(_.startsWith("family\tp.Port\tbranch\t"))
      branches should have size 2
      branches.head should include("GetOnly: score")
      branches.head should include("clones: 1 clones holding logic among 6 judged members")
      branches(1) should include("PutOnly: score")
    }
  }

  "whether a family is measured, how alike two token runs are and how the families rank" should {
    val cloned = fetchOf(
      (1 to 5).map(n => member(s"C$n", s"  def get(url: String): String = {\n$block    parts.take($n)\n  }\n"))*)

    "need the minimum of members, or fewer when two of them share a clone" in {
      val limits = Families.Limits(minimum = 6, minimumCloned = 3, score = 0)
      Families.measured(cloned, limits) shouldBe true
      Families.measured(cloned.copy(clones = Nil), limits) shouldBe false
      Families.measured(cloned.copy(clones = Nil), limits.copy(minimum = 5)) shouldBe true
    }

    "be the share of bigrams two runs have in common, none for runs holding none" in {
      Families.similarity(Nil, Nil) shouldBe 0.0
      Families.similarity(Seq("a"), Seq("a")) shouldBe 0.0
      Families.similarity(Seq("a", "b", "c"), Seq("a", "b", "c")) shouldBe 1.0
      Families.similarity(Seq("a", "b", "c"), Seq("a", "b", "d")) shouldBe (1.0 / 3.0)
    }

    "rank the highest score first, the larger smell and then the root's name among equals" in {
      val plain = fetchOf(clean*)
      val limits = Families.Limits(minimum = 5, minimumCloned = 3, score = 0)
      Families.ranked(Seq(plain, cloned), limits).map(_.score) shouldBe Seq(20, 0)
      Families.ranked(Seq(cloned, plain), limits).map(_.score) shouldBe Seq(20, 0)
    }
  }
}
