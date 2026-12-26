package ratchets.quality

import org.scalatest.flatspec.AnyFlatSpec
import org.scalatest.matchers.should.Matchers
import ratchets.TestRules

/** The `repo-decisions` rows: a method of the repository layer (the table's `repository` globs) with five counted
  * decisions or more; a lighter one, a method outside the layer is none.
  */
class RepoDecisionsTest extends AnyFlatSpec with Matchers {

  private val repoPath = "a/src/main/scala/org/example/a/repo/DepositRepo.scala"
  private val servicePath = "a/src/main/scala/org/example/a/DepositService.scala"
  private val daoPath = "trader/src/main/scala/org/example/trader/dao/OrderDao.scala"

  private def source(owner: String, name: String) =
    s"""package a
       |
       |final class $owner {
       |  def $name(n: Int): Int =
       |    if (n > 0) 1 else if (n > 1) 2 else if (n > 2) 3 else if (n > 3) 4 else if (n > 4) 5 else 0
       |  def light(n: Int): Int = if (n > 0) 1 else 0
       |}
       |""".stripMargin

  private val rules = RepoDecisions.Rules(
    repositories = Seq("**/repo/**", "trader/src/main/scala/org/example/trader/dao/**"),
    threshold = 5)

  private lazy val measured = QualityReport.measure(
    Seq(
      QualityReport.SourceFile(repoPath, source("DepositRepo", "stuck")),
      QualityReport.SourceFile(daoPath, source("OrderDao", "open")),
      QualityReport.SourceFile(servicePath, source("DepositService", "decide"))
    ),
    TestRules.Everything)
  private lazy val result = RepoDecisions.of(measured, rules)

  "a repo-decisions row" should "be a repository or dao method at the threshold, never a service method" in {
    result.heavy.map(h => h.key -> h.decisions) shouldBe Seq(
      s"$repoPath:DepositRepo.stuck" -> 6,
      s"$daoPath:OrderDao.open" -> 6)
  }

  it should "scan the layer's methods, and refuse a run that scanned none" in {
    result.scanned should be > 0
    result.scanned shouldBe (measured(repoPath) ++ measured(daoPath)).size
    an[IllegalStateException] should be thrownBy RepoDecisions.rows(RepoDecisions.Result(0, Nil))
  }

  it should "explain each heavy method by every decision it counts, with the line it is on" in {
    val explained = RepoDecisions.explained(result)
    explained should have size result.heavy.map(_.all.size).sum
    explained.head should startWith(s"repo-decisions\t$repoPath:DepositRepo.stuck\tdecision\t$repoPath:")
    result.heavy.head.path shouldBe repoPath
  }

  it should "read its rules from the effect rules table" in {
    val parsed = RepoDecisions.Rules.parse(Seq("# c", "repository\t**/repo/**\twhy", "limit\trepo-decisions\t5\twhy"))
    parsed shouldBe RepoDecisions.Rules(Seq("**/repo/**"), 5)
    an[IllegalStateException] should be thrownBy RepoDecisions.Rules.parse(Seq("limit\trepo-decisions\t5\twhy"))
    the[IllegalStateException] thrownBy RepoDecisions.Rules.parse(Seq("repository\t**/repo/**\twhy")) should have message
      s"${ratchets.quality.EffectMeasures.RulesTable} holds no `limit repo-decisions` row"
  }

  // the shapes of core's repositories (Paweł, 2026-12-19, "2 fix"): the first two reduced from QuillAmlAllowedAddressRepo.findActive
  // and QuillRefundRepo.stuckRefunds, the others the same text where Scala decides
  private val quotes =
    """package a
      |
      |final class QuoteRepo {
      |  def findActive(c: Int, now: Int) = ctx.run(quote {
      |    entries.filter(row => row.client == lift(c) && row.network == lift(c) && row.removedAt.isEmpty && row.expiresAt > lift(now) && row.z == lift(c))
      |  })
      |  def stuck(a: Int, b: Int) = ctx.run(quote(
      |    entries.filter(row => (row.status == lift(a) && row.resolved.isEmpty) || (row.status == lift(b) && row.at < lift(a)) ||
      |      (row.status == lift(b) && row.since.isEmpty))))
      |  def liftedInQuote(a: Boolean, b: Boolean, c: Int) = ctx.run(quote {
      |    entries.filter(row => row.flag == lift(a && b) && row.network == lift(c) && row.expiresAt > lift(c || b))
      |  })
      |  def scalaAroundQuote(a: Boolean, b: Boolean, c: Int) =
      |    if (a && b || c > 1) ctx.run(quote(entries.filter(row => row.x == lift(c) && row.y == lift(c) && row.z == lift(c))))
      |    else ctx.run(quote(entries.filter(row => row.x == lift(c))))
      |  def matchAroundQuote(kind: Option[Int], c: Int) = kind match {
      |    case Some(1) => ctx.run(quote(entries.filter(row => row.a == lift(c) && row.b == lift(c))))
      |    case Some(2) => ctx.run(quote(entries.filter(row => row.a == lift(c) || row.b == lift(c))))
      |    case Some(3) => ctx.run(quote(entries.filter(row => row.a == lift(c) && row.b == lift(c))))
      |    case Some(_) => ctx.run(quote(entries))
      |    case None => ctx.run(quote(entries.filter(row => row.b == lift(c))))
      |  }
      |  def withoutLift(c: Int) = ctx.run(quote {
      |    entries.filter(row => row.a.isEmpty && row.b.isEmpty && row.c.isEmpty && row.d.isEmpty && row.e.isEmpty)
      |  })
      |  def helperQuotes(a: Int, b: Int, limit: Int) = ctx.run(oldest(entries.filter(row =>
      |    (row.status == lift(a) && row.resolved.isEmpty) || (row.status == lift(b) && row.at < lift(a)) ||
      |      (row.status == lift(b) && row.since.isEmpty)), limit))
      |  def collectionLambda(a: Int, b: Int, limit: Int) = ctx.run(oldest(rows.filter(row =>
      |    (row.status == a && row.resolved.isEmpty) || (row.status == b && row.at < a) ||
      |      (row.status == b && row.since.isEmpty)), limit))
      |  def scalaCollection(a: Boolean, b: Boolean, c: Boolean, d: Boolean, e: Boolean) = a && b && c && d && e
      |}
      |""".stripMargin

  private lazy val quoted =
    RepoDecisions.of(QualityReport.measure(Seq(QualityReport.SourceFile(repoPath, quotes)), TestRules.Everything), rules)

  private def counted(method: String): Option[Int] =
    quoted.heavy.find(_.key.endsWith(s".$method")).map(_.decisions)

  "a Quill quote's && and ||" should "be a WHERE the database runs, no decision of the method" in {
    counted("findActive") shouldBe None // 5 `&&` in a quote filter
    counted("stuck") shouldBe None // 5 `&&`/`||`
    counted("withoutLift") shouldBe None // a quote with no lift in it
    counted("helperQuotes") shouldBe None // the same filter handed to a helper that quotes it: its lifts say so
  }

  it should "still count an operator of a lift: Scala evaluates what a lift carries" in {
    // the quote's own two `&&` are SQL, the `a && b` and `c || b` inside lift(..) are Scala's
    val decisions = QualityReport
      .measure(Seq(QualityReport.SourceFile(repoPath, quotes)), TestRules.Everything)(repoPath)
      .find(_.key.endsWith(".liftedInQuote"))
      .get
      .method
      .decisions
    decisions.map(_.what).sorted shouldBe Seq("&&", "||", "sql &&", "sql &&").sorted
  }

  it should "count what Scala decides around a quote, and a chain outside any quote" in {
    counted("scalaAroundQuote") shouldBe None // `if` + `&&` + `||` = 3; its quote's 2 `&&` would make 5
    counted("matchAroundQuote") shouldBe Some(6) // one plus five cases, the quotes' operators none
    counted("collectionLambda") shouldBe Some(6) // the same operators with no lift: a Scala collection's filter
    counted("scalaCollection") shouldBe Some(5) // one plus four `&&` outside a quote
  }

  "a table with no repository row" should "leave the measure off: no rules, no rows" in {
    RepoDecisions.Rules.parseIfDeclared(Seq("# a table", "adapter\t*/clients/**\ta reason of more than twenty characters")) shouldBe None
    RepoDecisions.Rules.parseIfDeclared(Seq("repository\t**/repo/**\ta reason", "limit\trepo-decisions\t5")).map(_.threshold) shouldBe Some(5)
  }
}
