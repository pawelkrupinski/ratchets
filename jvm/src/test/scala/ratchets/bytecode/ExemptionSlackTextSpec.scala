package ratchets.bytecode

import ratchets.bytecode.ExemptionSlack.{Contact, Cut, Slack, Use}
import org.scalatest.matchers.should.Matchers
import org.scalatest.wordspec.AnyWordSpec

/** The markdown of the exemption-slack report (ExemptionSlackText), over hand-built slacks: the summary, each class's
  * heading and verdict, each collaborator's flags and the cuts suggested or withheld.
  */
class ExemptionSlackTextSpec extends AnyWordSpec with Matchers {

  private def why(target: String) = s"why $target"

  private val folder = Slack(
    "a.Folder",
    ExemptionSlack.Frozen,
    fanOut = 2,
    uses = Seq(
      Use("a.Forwarded", Set.empty, Set(Contact.Parameter)),
      Use("a.Built", Set.empty, Set(Contact.Constructed))),
    coUsed = Nil,
    through = Nil,
    beside = Nil,
    fold = Some(Cut("fold the class away: it only forwards", Set("a.Forwarded", "a.Built"), Seq("a.Holder" -> 0)))
  )

  private val asker = Slack(
    "a.Asker",
    ExemptionSlack.Exempted("class"),
    fanOut = 14,
    uses = Seq(
      Use("a.Seam", Set("run"), Set.empty, required = Some("controller seam")),
      Use("a.State", Set("run", "stop"), Set(Contact.Held)),
      Use("a.Maker", Set.empty, Set(Contact.BuiltWith)),
      Use("a.Left", Set("sync", "send"), Set.empty),
      Use("a.Right", Set("sync", "send"), Set.empty),
      Use("a.Ported", Set("sync"), Set.empty),
      Use("a.Beside", Set("send"), Set.empty),
      Use("a.Idle", Set.empty, Set.empty)
    ),
    coUsed = Seq(Seq("a.Left", "a.Right")),
    through = Seq("a.Ported" -> "a.Left"),
    beside = Seq("a.Beside" -> "a.Right"),
    cuts = Seq(
      Cut("take the group into one helper", Set("a.Left", "a.Right"), Seq("a.Helper" -> 1)),
      Cut("take a.Ported through a.Left", Set("a.Ported"), Seq("a.Holder" -> 3)))
  )

  private val stuck = Slack("a.Stuck", ExemptionSlack.Frozen, fanOut = 30, uses = Seq(Use("a.Only", Set("go"), Set.empty)), Nil, Nil, Nil)

  private def report(slacks: Seq[Slack], preface: Seq[String] = Nil) = ExemptionSlackText.report(slacks, why, 9, preface)

  "the report" should {
    "refuse to say nothing about no class" in {
      val refused = intercept[IllegalArgumentException](report(Nil))
      refused.getMessage shouldBe "no exempt or frozen class was read: nothing measured"
    }

    "open with a summary counting the classes read, the exemptions and the frozen rows, and who comes within the limit" in {
      val text = report(Seq(folder, asker, stuck))
      text should startWith("# Exemption slack\n\nEvery fan-out exemption naming one class and every frozen `fanout` row")
      text should include("3 classes read (1 exemptions, 2 frozen rows); 1 would come within the limit (9): " +
        "`Folder` 2 -> fold away, sum -2.")
      report(Seq(stuck)) should include("0 would come within the limit (9).")
    }

    "put the preface after the summary, and sort the classes by the fall in their fan-out, then by name" in {
      val text = report(Seq(stuck, asker, folder), preface = Seq("Required seams:", "- one"))
      text should include(".\n\nRequired seams:\n- one\n\n## `a.Asker`")
      text.indexOf("## `a.Asker`") should be < text.indexOf("## `a.Folder`")
      text.indexOf("## `a.Folder`") should be < text.indexOf("## `a.Stuck`")
    }

    "head each class with its source and estimate, and say when a class within the limit may be stale or a candidate" in {
      val text = report(Seq(folder, asker, stuck))
      text should include("## `a.Folder`, frozen fan-out row: 2 -> fold away, sum -2 (within the limit: a candidate cut)")
      text.linesIterator.toSeq should contain("## `a.Stuck`, frozen fan-out row: 30 -> 30")
      val stale = asker.copy(cuts = Seq(Cut("take the group into one helper", Set.empty, Seq("a.Helper" -> -5))), fanOut = 9)
      report(Seq(stale)) should include("(within the limit: the exemption may be stale)")
    }

    "flag each collaborator by what it is" in {
      val lines = report(Seq(folder, asker)).linesIterator.toSeq
      lines should contain("- `a.Seam` (why a.Seam): run -- **required** (controller seam): never cut")
      lines should contain(
        "- `a.State` (why a.State): run, stop -- own state: the class builds or keeps it itself -- no cut (wrapping it into a helper only moves it)")
      lines should contain("- `a.Maker` (why a.Maker): no method -- **builds another**: used only while the class is built")
      lines should contain("- `a.Left` (why a.Left): send, sync -- **co-used** with `Right`")
      lines should contain("- `a.Ported` (why a.Ported): sync -- **reached through** `Left`, which hands it out")
      lines should contain("- `a.Beside` (why a.Beside): send -- only beside `Right`")
      lines should contain("- `a.Idle` (why a.Idle): no method")
      lines should contain("- `a.Forwarded` (why a.Forwarded): no method -- **pass-through**: only forwarded into a constructor or factory")
      lines should contain(
        "- `a.Built` (why a.Built): no method -- built here: constructed while the class is built (inject it instead; it stays counted)")
    }

    "say the cuts suggested, those withheld because the sum does not fall, and when none lowers it" in {
      val lines = report(Seq(folder, asker, stuck)).linesIterator.toSeq
      lines should contain(
        "Suggested cut (14 -> 12, sum -1): take the group into one helper (class -2, `Helper` +1: sum -1).")
      lines should contain(
        "Not suggested (the summed fan-out does not fall): take a.Ported through a.Left (class -1, `Holder` +3: sum +2).")
      lines should contain("Suggested cut (2 -> fold away, sum -2): fold the class away: it only forwards (class -2: sum -2).")
      lines should contain("Suggested cut: none found -- no cut lowers the summed fan-out.")
    }
  }
}
