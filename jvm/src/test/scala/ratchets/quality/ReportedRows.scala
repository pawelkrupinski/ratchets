package ratchets.quality

import java.nio.charset.StandardCharsets
import java.nio.file.{Files, Path}

import scala.jdk.CollectionConverters.*

/** What the specs of an opt-in kind ask of `QualityReport`: its rows for a repository of one test source. */
object ReportedRows {

  /** The rows naming `kind`, for a test source `test` at `app/src/test/scala/A.scala` beside one empty main source, under
    * these measure rules.
    */
  def of(kind: String, measureRules: String, test: String): Seq[String] = {
    val root = Files.createTempDirectory(kind)
    put(root.resolve("quality/baselines/measure-rules.tsv"), measureRules)
    put(root.resolve("quality/baselines/effect-rules.tsv"), "limit\tmixed-cyclomatic\t1\n")
    put(root.resolve("app/src/test/scala/A.scala"), test)
    put(root.resolve("app/src/main/scala/B.scala"), "object B\n")
    val rows = root.resolve("rows.tsv")
    val empty = put(root.resolve("empty.tsv"), "")
    // the report refuses a run with no effect site at all (its vacuity floor)
    val sites = put(root.resolve("sites.tsv"), "app/src/main/scala/B.scala\t1\tB.f\tfile\n")
    QualityReport.main(
      Array("--root", root.toString, "--rows", rows.toString, "--tasty-inputs", empty, "--effects", sites, "--touches", empty))
    Files.readAllLines(rows).asScala.toSeq.filter(_.contains(kind))
  }

  private def put(path: Path, text: String): String = {
    Files.createDirectories(path.getParent)
    Files.write(path, text.getBytes(StandardCharsets.UTF_8))
    path.toString
  }
}
