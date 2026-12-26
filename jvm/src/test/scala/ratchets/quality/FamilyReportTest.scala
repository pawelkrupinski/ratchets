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
}
