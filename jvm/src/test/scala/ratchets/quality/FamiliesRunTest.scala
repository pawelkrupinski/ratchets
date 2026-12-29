package ratchets.quality

import java.io.ByteArrayOutputStream
import java.nio.file.Files

import org.scalatest.LoneElement
import org.scalatest.matchers.should.Matchers
import org.scalatest.wordspec.AnyWordSpec

class FamiliesRunTest extends AnyWordSpec with Matchers with LoneElement {

  private def run(args: String*): String = {
    val out = new ByteArrayOutputStream
    Console.withOut(out)(FamiliesRun.main(args.toArray))
    out.toString("UTF-8")
  }

  "the families run" should {
    "name each source it could not read, after its summary line" in {
      val root = Files.createTempDirectory("families-run")
      val sources = Files.createDirectories(root.resolve("mod/src/main/scala/a"))
      Files.writeString(sources.resolve("Bad.scala"), "object {")
      val lines = run("--root", root.toString).linesIterator.toSeq
      lines.head should startWith("families: 0 abstractions, 0 families measured, 0 past")
      lines.head should include("1 sources unread")
      lines.tail.loneElement should startWith("unread: ")
    }

    "print a line for each family past the score limit, after the unread sources" in {
      val root = Files.createTempDirectory("families-run")
      val sources = Files.createDirectories(root.resolve("mod/src/main/scala/tools"))
      Files.writeString(sources.resolve("Fetch.scala"), "package tools\n\ntrait Fetch {\n  def get(url: String): String\n}\n")
      val block =
        "    val parts = url.split('/').toList.filter(p => p.nonEmpty && p != \"..\").map(_.trim.toLowerCase(java.util.Locale.ROOT)).distinct.sorted.mkString(\"|\")\n"
      val predicate =
        "  private def busy(code: Int): Boolean = code == 429 || code == 503 || code == 502 || (code >= 520 && code <= 530)\n"
      (1 to 6).foreach { n =>
        Files.writeString(
          sources.resolve(s"M$n.scala"),
          s"package tools\n\nfinal class M$n extends Fetch {\n  def get(url: String): String = {\n$block    if (busy(url.length + $n)) parts.take($n) else parts.drop($n)\n  }\n$predicate}\n")
      }
      val lines = run("--root", root.toString).linesIterator.toSeq
      lines.head should include("1 past 20")
      lines.tail.loneElement should startWith("family tools.Fetch past 20 (rows: ")
    }

    "refuse a call without its root, naming its usage" in {
      intercept[IllegalArgumentException](run()).getMessage should startWith("ratchets.quality.FamiliesRun --root")
    }
  }
}
