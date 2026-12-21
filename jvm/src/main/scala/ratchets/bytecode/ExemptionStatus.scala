package ratchets.bytecode

import ratchets.bytecode.Coupling.{Exemption, Exemptions, Graph, PackageStats}
import ratchets.bytecode.CouplingBaseline.Limits

/** WHAT EVERY EXEMPTION ROW IS WORTH NOW (`CouplingReport --exempted`): for each row of the coupling exemption table the
  * value its subject measures today, the limit that value is held to without the row, and a verdict. A row whose
  * subject is within its limit (or is gone, or is no longer judged) exempts nothing: it is STALE, and the report
  * refuses it ([[refusals]], exit 1), so a table cannot keep rows its code has outgrown. A subject the measure cannot
  * read at all (no class in the graph) is exit 2 ([[exitCode]]).
  *
  * Every kind of [[Exemptions.AllKinds]] is answered (the spec's drift check): `class`, `registry`, `config` by the
  * held fan-out of the classes the row names; `root` by taking the row away and comparing every row the measure
  * writes; `package`, `foundation` by the distance (and collaborator distance) of the packages it names; the four data
  * kinds by their own measured value; `ce` by the package's Ce; `ce-foundation` by the Ce it takes away;
  * `module-foundation` by the cross-module references into the module; `module-pair` by the pair's edge. The kinds
  * that declare a contract (`contract`, `member`, `contract-size`) are no limit exemption: [[Verdict.NotJudged]].
  */
object ExemptionStatus {

  enum Verdict {
    case Live, Stale, Gone, Unmeasured, NotJudged
  }

  /** One row's answer. `measured` and `limit` are None where the kind has no such number; `note` says why a row with
    * no measured value is stale.
    */
  final case class Status(row: Exemption, measured: Option[Int], limit: Option[Int], verdict: Verdict, note: String = "") {

    /** `kind subject measured limit verdict`, TAB-separated, an absent number empty. */
    def line: String =
      Seq(row.kind, row.pattern, measured.fold("")(_.toString), limit.fold("")(_.toString), verdict.toString.toLowerCase)
        .mkString("\t")

    /** Why the row is refused: None for a row that holds or is no limit exemption. */
    def refusal: Option[String] = (verdict, measured, limit) match {
      case (Verdict.Stale, Some(value), Some(bound)) =>
        Some(s"stale exemption: ${row.kind} ${row.pattern} measured $value <= limit $bound; delete the row")
      case (Verdict.Stale, _, _) =>
        Some(s"stale exemption: ${row.kind} ${row.pattern} is not judged ($note); delete the row")
      case (Verdict.Gone, _, _) =>
        Some(s"stale exemption: ${row.kind} ${row.pattern} names nothing in the code (gone: $note); delete the row")
      case (Verdict.Unmeasured, _, _) =>
        Some(s"cannot measure exemption: ${row.kind} ${row.pattern} ($note)")
      case _ => None
    }
  }

  /** What the measure read: the graph, the data rules' measure and values, the limits rows are held to. */
  final case class Measure(graph: Graph, data: DataCoupling.Measured, dataRows: Seq[DataCoupling.Row], limits: Limits = Limits())

  val NotJudgedKinds: Set[String] = Set("contract", "member", Exemptions.ContractSizeKind)

  val Header: Seq[String] = Seq(
    "# EXEMPTIONS MEASURED (bin/coupling-report --exempted writes it): kind, subject, measured (what the subject measures now), limit (what it is held to",
    "# without the row), verdict (live: past its limit, the row holds; stale/gone: delete the row; notjudged: a contract row, no limit)."
  )

  def statuses(measure: Measure, exemptions: Exemptions): Seq[Status] =
    if (measure.graph.types.isEmpty)
      exemptions.rows.map(r => Status(r, None, None, verdictWhenNothingRead(r), "the graph has no class: the class files were not read"))
    else {
      val context = Context(measure, exemptions)
      exemptions.rows.map(context.status)
    }

  private def verdictWhenNothingRead(row: Exemption): Verdict =
    if (NotJudgedKinds(row.kind)) Verdict.NotJudged else Verdict.Unmeasured

  def lines(all: Seq[Status]): Seq[String] = Header ++ all.map(_.line)

  def refusals(all: Seq[Status]): Seq[String] = all.flatMap(_.refusal)

  /** 0 every row holds, 1 a row is stale or gone, 2 a row could not be measured. */
  def exitCode(all: Seq[Status]): Int =
    if (all.exists(_.verdict == Verdict.Unmeasured)) 2
    else if (all.exists(s => s.verdict == Verdict.Stale || s.verdict == Verdict.Gone)) 1
    else 0

  private final class Context(measure: Measure, exemptions: Exemptions) {
    private val graph = measure.graph
    private val limits = measure.limits
    private val classNames: Seq[String] = graph.types.map(_.name)
    private val packageNames: Set[String] = classNames.map(graph.packageOf).toSet
    private val moduleNames: Set[String] = graph.types.map(_.module).toSet
    private val held: Map[String, Int] = Coupling.heldFanOut(graph, exemptions)
    private def packagesWith(foundations: Set[String]): Seq[PackageStats] =
      Coupling.packages(graph, exemptions.isRoot, foundations & packageNames)
    private val packages: Seq[PackageStats] = packagesWith(exemptions.ceFoundations)

    def status(row: Exemption): Status =
      if (NotJudgedKinds(row.kind)) Status(row, None, None, Verdict.NotJudged)
      else if (Exemptions.DataKinds(row.kind)) data(row)
      else if (Exemptions.FanOutKinds(row.kind) || Exemptions.DistanceKinds(row.kind)) classOrPackage(row)
      else foundationOrCe(row)

    private def classOrPackage(row: Exemption): Status = row.kind match {
      case "root"                   => root(row)
      case "package" | "foundation" => distance(row)
      case _                        => fanOut(row)
    }

    private def foundationOrCe(row: Exemption): Status = row.kind match {
      case Exemptions.CeKind               => ce(row)
      case Exemptions.CeFoundationKind     => ceFoundation(row)
      case Exemptions.ModuleFoundationKind => moduleFoundation(row)
      case Exemptions.ModulePairKind       => modulePair(row)
      case other                           => throw new IllegalArgumentException(s"no exemption verdict for kind `$other`")
    }

    private def gone(row: Exemption, note: String) = Status(row, None, None, Verdict.Gone, note)

    /** Within the limit is stale, past it live. */
    private def againstLimit(row: Exemption, measured: Int, limit: Int) =
      Status(row, Some(measured), Some(limit), if (measured <= limit) Verdict.Stale else Verdict.Live)

    private def fanOut(row: Exemption): Status = {
      val named = classNames.filter(row.matches)
      if (named.isEmpty) gone(row, "no class matches")
      else againstLimit(row, named.map(held).maxOption.getOrElse(0), limits.fanOut)
    }

    /** A root counts toward no package's numbers and no data rule: stale when taking the row away changes no row. */
    private def root(row: Exemption): Status = {
      val named = classNames.filter(row.matches)
      if (named.isEmpty && !packageNames.exists(row.matches)) gone(row, "no class or package matches")
      else {
        val without = Exemptions(exemptions.rows.diff(Seq(row)))
        val unchanged = rowsOf(exemptions) == rowsOf(without)
        Status(row, named.map(held).maxOption, Some(limits.fanOut), if (unchanged) Verdict.Stale else Verdict.Live,
          "taking the row away changes no row of the measure")
      }
    }

    /** Every row the measure holds under `of`, but a `ce` row at or under its limit (every package has one). */
    private def rowsOf(of: Exemptions): Seq[String] =
      (CouplingBaseline.baselineRows(graph, limits, None, of) ++
        DataCoupling.baselineRows(DataCoupling.all(measure.data, of), of)).filterNot(withinCe)

    private def withinCe(line: String): Boolean =
      line.split("\t") match {
        case Array("ce", _, value) => value.toInt <= limits.newPackageCe
        case _                     => false
      }

    private def distance(row: Exemption): Status = {
      if (!packageNames.exists(row.matches)) gone(row, "no package matches")
      else {
        val judged = packages.filter(p => row.matches(p.name) && p.types >= limits.distanceMinTypes)
        val collaborator =
          measure.dataRows.filter(r => r.kind == "collaborator-distance" && row.matches(r.key)).map(_.value)
        val measured = (judged.map(p => Coupling.hundredths(p.distance)) ++ collaborator).maxOption
        measured.fold(Status(row, None, Some(limits.distance), Verdict.Stale, s"fewer than ${limits.distanceMinTypes} types"))(
          againstLimit(row, _, limits.distance))
      }
    }

    private def data(row: Exemption): Status = {
      val packageRule = row.kind == "collaborator-distance"
      val limit = if (packageRule) DataCoupling.CollaboratorDistanceLimit else DataCoupling.classLimit(row.kind)
      val found = measure.dataRows.find(r => r.kind == row.kind && r.key == row.pattern)
      if (!(if (packageRule) packageNames(row.pattern) else graph.byName.contains(row.pattern)))
        gone(row, if (packageRule) "no such package" else "no such class")
      else found.fold(Status(row, None, Some(limit), Verdict.Stale, s"the ${row.kind} rule measures no value for it"))(f =>
        againstLimit(row, f.value, limit))
    }

    private def ce(row: Exemption): Status =
      packages.find(_.name == row.pattern).fold(gone(row, "no such package"))(p => againstLimit(row, p.cePackages, limits.newPackageCe))

    /** The packages whose Ce the row lowers: none, and the row exempts nothing. */
    private def ceFoundation(row: Exemption): Status =
      if (!packageNames(row.pattern)) gone(row, "no such package")
      else {
        val without = packagesWith(exemptions.ceFoundations - row.pattern).map(p => p.name -> p.cePackages).toMap
        val lowered = packages.count(p => without.get(p.name).exists(_ != p.cePackages))
        Status(row, Some(lowered), Some(0), if (lowered == 0) Verdict.Stale else Verdict.Live)
      }

    private def moduleFoundation(row: Exemption): Status =
      if (!moduleNames(row.pattern)) gone(row, "no such module")
      else {
        val into = graph.known.count { case (from, to) =>
          graph.byName(to).module == row.pattern && graph.byName(from).module != row.pattern
        }
        Status(row, Some(into), Some(0), if (into == 0) Verdict.Stale else Verdict.Live)
      }

    private def modulePair(row: Exemption): Status = {
      val edges = Coupling.moduleEdges(graph, exemptions.moduleFoundations & moduleNames)
      row.pattern.split("->", -1) match {
        case Array(from, to) =>
          edges.get((from, to)).fold(gone(row, "the modules have no edge"))(n => Status(row, Some(n), None, Verdict.Live))
        case _ => gone(row, "not `a->b`")
      }
    }
  }
}
