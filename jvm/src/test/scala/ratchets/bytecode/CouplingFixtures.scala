package ratchets.bytecode

import java.nio.file.Files
import scala.jdk.CollectionConverters.*

/** The coupling specs' fixture classes (`ratchets.bytecode.couplingfixture.*`), read from their class files as
  * project/CouplingAnalysis.scala reads production ones.
  */
object CouplingFixtures {

  /** Every class file of `pkg` (its own directory, not its sub-packages'), read. */
  def compiled(pkg: String): Seq[ClassReferences.Compiled] = compiledFiles(pkg).map { case (_, bytes) => ClassReferences.read(bytes) }

  /** Every class file of `pkg` (its own directory), as its file name and bytes, in name order. */
  def compiledFiles(pkg: String): Seq[(String, Array[Byte])] = {
    // sbt 2 exports the test classes as a jar: read a `jar:` resource through the jar's file system
    val uri = getClass.getResource("/" + pkg.replace('.', '/')).toURI
    val dir =
      if (uri.getScheme == "jar")
        scala.util
          .Try(java.nio.file.FileSystems.newFileSystem(uri, java.util.Map.of[String, Any]()))
          .getOrElse(java.nio.file.FileSystems.getFileSystem(uri))
          .provider()
          .getPath(uri)
      else java.nio.file.Paths.get(uri)
    Files
      .list(dir)
      .iterator
      .asScala
      .toSeq
      .filter(_.toString.endsWith(".class"))
      .sortBy(_.toString)
      .map(p => p.getFileName.toString -> Files.readAllBytes(p))
  }
}
