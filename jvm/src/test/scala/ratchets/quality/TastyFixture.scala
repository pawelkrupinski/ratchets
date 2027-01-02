package ratchets.quality

import java.nio.charset.StandardCharsets
import java.nio.file.{Files, Path, Paths}

import scala.jdk.CollectionConverters.*

import ratchets.LibraryTree

/** A TASTy rules' fixture: its source (`source`, from the repository root), its lines as its tests read their marks
  * (`// <mark>` ending a line the kind must flag), and the TASTy files `names` alone read as the real measure reads a
  * module's, typed against the test classes (where `anchor` is) and the Scala library.
  */
final class TastyFixture(source: String, names: Seq[String], anchor: Class[?]) {

  val (root, path) = LibraryTree.locate(source)

  lazy val reading: TastyRules.Reading = TastyRules.read(root, Seq(module))

  lazy val lines: Seq[String] = Files.readAllLines(root.resolve(path), StandardCharsets.UTF_8).asScala.toSeq

  /** The lines ending with `// mark`, from 1. */
  def marked(mark: String): Seq[Int] =
    lines.zipWithIndex.collect { case (line, index) if line.trim.endsWith(s"// $mark") => index + 1 }

  /** The first line holding `text`, from 1. */
  def lineOf(text: String): Int = lines.indexWhere(_.contains(text)) + 1

  private def module: ListAppends.Module = {
    val directory = Files.createTempDirectory("fixture-tasty")
    for (name <- names) {
      val tasty = Option(anchor.getResourceAsStream(s"/ratchets/quality/$name.tasty"))
        .getOrElse(throw new IllegalStateException(s"no $name.tasty in the test classes"))
      try Files.copy(tasty, directory.resolve(s"$name.tasty"))
      finally tasty.close()
    }
    ListAppends.Module("quality", Seq(directory), Seq(locationOf(anchor), locationOf(classOf[List[?]])))
  }

  private def locationOf(type_ : Class[?]): Path = Paths.get(type_.getProtectionDomain.getCodeSource.getLocation.toURI)
}
