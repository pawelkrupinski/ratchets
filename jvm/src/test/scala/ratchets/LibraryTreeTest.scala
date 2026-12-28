package ratchets

import java.nio.charset.StandardCharsets
import java.nio.file.{Files, Path}
import org.scalatest.flatspec.AnyFlatSpec
import org.scalatest.matchers.should.Matchers
import scala.jdk.CollectionConverters.*

/** The specs run from the library's checkout and from a consumer's, which holds the library as `vendor/ratchets` and
  * runs them in its own directory. A spec that walks up from the working directory itself finds only the first: one
  * looking for `jvm/src/test` aborted in a consumer's build with `None.get`. Every such lookup goes through
  * `LibraryTree`, which knows both.
  */
class LibraryTreeTest extends AnyFlatSpec with Matchers {

  private val WorkingDirectoryLookups = Seq("""Paths.get("")""", """Paths.get(".")""", "\"user.dir\"")

  private def scalaSources(root: Path): List[Path] = {
    val stream = Files.walk(root)
    try stream.iterator.asScala.filter(_.toString.endsWith(".scala")).toList
    finally stream.close()
  }

  "the library's test sources" should "find the working directory through LibraryTree alone" in {
    val testSources = LibraryTree.file("jvm/src/test/scala")
    val sources = scalaSources(testSources)
    sources.size should be > 100
    val offenders = for {
      source <- sources
      if !Set("LibraryTree.scala", "LibraryTreeTest.scala").contains(source.getFileName.toString)
      (line, number) <- new String(Files.readAllBytes(source), StandardCharsets.UTF_8).linesIterator.zipWithIndex
      if WorkingDirectoryLookups.exists(line.contains)
    } yield s"${testSources.relativize(source)}:${number + 1}"
    offenders shouldBe Nil
  }
}
