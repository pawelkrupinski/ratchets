package ratchets.quality

import java.nio.file.{Files, Path, Paths}

import scala.collection.immutable.VectorBuilder
import scala.quoted.Quotes
import scala.tasty.inspector.{Inspector, Tasty, TastyInspector}
import scala.util.Try

import ListAppends.{Hit, Module, Result}

/** The TASTy rules' shared reading: every rule over the compiled code (the List appends, the throwables interpolated into a
  * log message) walks the same `.tasty` files of the same modules, so the inspector runs ONCE per module and hands each
  * compilation unit to every rule. A rule is a [[UnitRule]]; its rows and explain lines are its own object's.
  */
private[quality] object TastyRules {

  /** One rule over one compilation unit's TASTy: the hits at positions in that unit's own source. */
  trait UnitRule {

    /** What a failed read of a module names. */
    def label: String

    def hits(using quotes: Quotes)(root: Path, unit: quotes.reflect.Tree): Vector[Hit]
  }

  /** Each rule's [[Result]], in the rules' order, over `modules`' compiled code, each source path relative to `root`;
    * `excluded` paths are not read (a fixture holding the shapes on purpose). A module whose TASTy the inspector cannot
    * read fails, naming it: a module left out would be a hole in the ratchet.
    */
  def read(root: Path, modules: Seq[Module], rules: Seq[UnitRule], excluded: Set[String] = Set.empty): Seq[Result] = {
    val read = modules.map(inspectModule(root, _, rules))
    val files = read.map(_._2).sum
    rules.indices.map { index =>
      val hits = read.flatMap(_._1(index)).filterNot(hit => excluded.contains(hit.path))
      Result(hits.distinct.sortBy(hit => (hit.path, hit.line, hit.call)), files)
    }
  }

  /** The paths of a `:`-joined list, none for an empty entry. */
  def split(paths: String): Seq[Path] =
    paths.split(java.io.File.pathSeparatorChar).toSeq.filter(_.nonEmpty).map(Paths.get(_))

  /** One module's hits for each rule and the count of its TASTy files. */
  private def inspectModule(root: Path, module: Module, rules: Seq[UnitRule]): (Vector[Vector[Hit]], Int) = {
    val tastyFiles = module.classDirectories.filter(Files.isDirectory(_)).flatMap(tastyUnder)
    val collector = new Collector(root, rules)
    inspectAll(tastyFiles, module, collector, rules)
    (collector.result, tastyFiles.size)
  }

  /** The inspector throws on a TASTy it cannot unpickle (a newer compiler's, a truncated file) and answers false when
    * the compile it runs reports errors; either way the module fails, named, with that as the cause.
    */
  private def inspectAll(tastyFiles: Seq[Path], module: Module, collector: Collector, rules: Seq[UnitRule]): Unit =
    if (tastyFiles.nonEmpty)
      Try(
        TastyInspector.inspectAllTastyFiles(
          tastyFiles.map(_.toString).toList,
          Nil,
          module.classpath.map(_.toString).toList
        )(collector)
      )
        .filter(identity)
        .failed
        .foreach(cause =>
          throw new IllegalStateException(
            s"${rules.map(_.label).mkString("/")}: the TASTy of module ${module.name} could not be read",
            cause))

  private def tastyUnder(directory: Path): Seq[Path] = QualityReport.filesEnding(directory, ".tasty").sorted

  /** Reads one module's TASTy; `result` is complete once the inspector returns. Used by one thread. */
  final private class Collector(root: Path, rules: Seq[UnitRule]) extends Inspector {
    private val found = rules.map(_ => new VectorBuilder[Hit])

    def result: Vector[Vector[Hit]] = found.map(_.result()).toVector

    def inspect(using quotes: Quotes)(tastys: List[Tasty[quotes.type]]): Unit =
      for {
        tasty <- tastys
        (rule, builder) <- rules.zip(found)
      } builder ++= rule.hits(root, tasty.ast)
  }
}
