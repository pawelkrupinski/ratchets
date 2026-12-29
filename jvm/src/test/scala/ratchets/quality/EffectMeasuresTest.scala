package ratchets.quality

import java.nio.file.Files

import org.scalatest.matchers.should.Matchers
import org.scalatest.wordspec.AnyWordSpec

class EffectMeasuresTest extends AnyWordSpec with Matchers {

  "an effect-sites file with no site" should {
    "fail the measure, naming the file (the build read nothing)" in {
      val root = Files.createTempDirectory("effect-measures")
      val effects = Files.write(root.resolve("sites.tsv"), Array.emptyByteArray)
      val failure = intercept[IllegalStateException](
        EffectMeasures.of(root, Nil, Map.empty, effects, root.resolve("touches.tsv")))
      failure.getMessage shouldBe s"quality: $effects holds no effect site"
    }
  }

  "an effect-sites file with a source read twice and a clock read twice" should {
    "write the repeat-reads row and the clock-reads row of the methods reading them" in {
      val root = Files.createTempDirectory("effect-measures")
      Files.createDirectories(root.resolve("quality/baselines"))
      Files.writeString(root.resolve(EffectMeasures.RulesTable), "limit\tmixed-cyclomatic\t10\tthe most decisions a method reading IO may hold\n")
      val repeats = "worker/src/main/scala/a/Repeats.scala"
      val repeatsText = "package a\n\nfinal class Repeats(repo: Repo) {\n  def twice(id: Int): Unit = {\n    repo.find(id)\n    repo.find(id)\n  }\n}\n"
      val stream = "worker/src/main/scala/a/Stream.scala"
      val streamText =
        "package a\n\nfinal class Stream(clock: java.time.Clock) {\n  def open(): Unit = {\n    stamp()\n    queued()\n  }\n" +
          "  def stamp(): java.time.Instant = clock.instant()\n  def queued(): java.time.Instant = clock.instant()\n}\n"
      val sources = Seq(QualityReport.SourceFile(repeats, repeatsText), QualityReport.SourceFile(stream, streamText))
      def site(path: String, line: Int, method: String, reaches: String, entry: String) =
        Seq(path, line.toString, method, reaches, entry).mkString("\t")
      val read = "a.MongoRepo#find"
      val lines = Seq(
        site(repeats, 5, "a.Repeats#twice", s"$read -> com.mongodb.X#y", read),
        site(repeats, 6, "a.Repeats#twice", s"$read -> com.mongodb.X#y", read),
        site(stream, 5, "a.Stream#open", "a.Stream#stamp -> java.time.Clock#instant", ""),
        site(stream, 6, "a.Stream#open", "a.Stream#queued -> java.time.Clock#instant", ""),
        site(stream, 8, "a.Stream#stamp", "java.time.Clock#instant", ""),
        site(stream, 9, "a.Stream#queued", "java.time.Clock#instant", ""))
      val effects = Files.writeString(root.resolve("sites.tsv"), lines.mkString("", "\n", "\n"))
      val touches = Files.writeString(root.resolve("touches.tsv"), "")
      val measures = EffectMeasures.of(root, sources, QualityReport.measure(sources), effects, touches)
      measures.rows should contain(s"repeat-reads\t$repeats:Repeats.twice\t2")
      measures.rows should contain(s"clock-reads\t$stream:Stream.open\t2")
    }
  }
}
