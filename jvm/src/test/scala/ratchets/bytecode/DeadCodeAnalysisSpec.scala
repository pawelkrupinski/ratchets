package ratchets.bytecode

import org.scalatest.matchers.should.Matchers
import org.scalatest.wordspec.AnyWordSpec

import java.nio.charset.StandardCharsets
import java.nio.file.{Files, Path}

/** The dead-code model read from the build's exports (DeadCodeAnalysis.model) and the repository's text that names a
  * class to load (DeadCodeAnalysis.mentionedText), over a throwaway git repository.
  */
class DeadCodeAnalysisSpec extends AnyWordSpec with Matchers {

  private def write(repo: Path, path: String, text: String): Unit = {
    val file = repo.resolve(path)
    Files.createDirectories(file.getParent)
    Files.write(file, text.getBytes(StandardCharsets.UTF_8))
  }

  private def git(repo: Path, args: String*): Unit = {
    val process = new ProcessBuilder(("git" +: args)*).directory(repo.toFile).redirectErrorStream(true).start()
    val output = new String(process.getInputStream.readAllBytes(), StandardCharsets.UTF_8)
    withClue(output)(process.waitFor() shouldBe 0)
  }

  private def tracked(files: Map[String, String]): Path = {
    val repo = Files.createTempDirectory("dead-code-analysis")
    git(repo, "init", "-q")
    files.foreach { case (path, text) => write(repo, path, text) }
    git(repo, "add", "-A")
    repo
  }

  "the text that may name a class to load" should {
    "hold a module's resources, the deploy directories, build.sbt and the dotted string literals of Scala sources" in {
      val repo = tracked(
        Map(
          "mod/src/main/resources/application.conf" -> "conf-text",
          "mod/src/test/resources/fixture.conf" -> "test-resource-text",
          "mod/src/main/resources/db/migration/V1__init.sql" -> "migration-text",
          "mod/src/main/resources/queries.sql" -> "sql-resource-text",
          "k8s/job.yaml" -> "k8s-text",
          "docker/Dockerfile" -> "docker-text",
          "bin/run" -> "bin-text",
          "tools/gen" -> "tools-text",
          ".github/workflows/ci.yml" -> "workflow-text",
          "build.sbt" -> "build-text",
          "k8s/query.sql" -> "sql-deploy-text",
          "docs/readme.md" -> "readme-text",
          "other/src/main/notes.txt" -> "notes-text",
          "mod/src/main/scala/A.scala" -> "object A { val job = \"org.example.HttpCallJob\"; val plain = \"word\" }"
        ))
      val text = DeadCodeAnalysis.mentionedText(repo)
      val texts = text.linesIterator.toSeq
      texts should contain allOf ("conf-text", "test-resource-text", "k8s-text", "docker-text", "bin-text", "tools-text",
      "workflow-text", "build-text", "org.example.HttpCallJob")
      text should not include "migration-text"
      text should not include "sql-resource-text"
      text should not include "sql-deploy-text"
      text should not include "readme-text"
      text should not include "notes-text"
      text should not include "plain"
    }

    "leave out a file of 4 MB or more and a tracked Scala source gone from disk" in {
      val repo = tracked(
        Map("k8s/small.txt" -> "small-text", "k8s/big.txt" -> ("big-text" * 600000), "gone/src/main/scala/G.scala" -> "x"))
      Files.delete(repo.resolve("gone/src/main/scala/G.scala"))
      val text = DeadCodeAnalysis.mentionedText(repo)
      text should include("small-text")
      text should not include "big-text"
    }

    "refuse a directory git cannot list" in {
      val notRepo = Files.createTempDirectory("dead-code-analysis-none")
      val error = intercept[IllegalStateException](DeadCodeAnalysis.mentionedText(notRepo))
      error.getMessage shouldBe "git ls-files failed"
    }
  }

  "the model" should {
    "read each production source's text, a test-side Java source's text and no test-side Scala source's" in {
      val repo = tracked(
        Map(
          "mod/src/main/scala/A.scala" -> "object A",
          "mod/src/test/java/J.java" -> "class J {}",
          "mod/src/test/scala/T.scala" -> "object T"
        ))
      val main = ExportedModule(
        "mod",
        Nil,
        classes = Seq("mod/src/main/scala/A.scala" -> "a.A"),
        products = Nil,
        binaries = Seq("a.A" -> "a.A$"),
        internalDependencies = Seq("a.A" -> "a.B"),
        externalDependencies = Seq("a.A" -> "other.C$", "a.A" -> "unknown.D"),
        abstractClasses = Set.empty,
        usedNames = Seq("a.A" -> "run", "a.A" -> "stop")
      )
      val test = ExportedModule(
        "mod",
        Nil,
        classes = Seq("mod/src/test/java/J.java" -> "J", "mod/src/test/scala/T.scala" -> "T"),
        products = Nil,
        binaries = Seq("other.C" -> "other.C$"),
        internalDependencies = Nil,
        externalDependencies = Nil,
        abstractClasses = Set.empty,
        usedNames = Seq("a.A" -> "run")
      )
      val model = DeadCodeAnalysis.model(
        repo,
        Seq(
          DeadCodeAnalysis.Analysed("mod", DeadCode.SourceSide.Main, main),
          DeadCodeAnalysis.Analysed("mod", DeadCode.SourceSide.Test, test)))
      val bySource = model.sources.map(s => s.path -> s).toMap
      bySource("mod/src/main/scala/A.scala").text shouldBe "object A"
      bySource("mod/src/main/scala/A.scala").binaries shouldBe Map("a.A$" -> "a.A")
      bySource("mod/src/test/java/J.java").text shouldBe "class J {}"
      bySource("mod/src/test/scala/T.scala").text shouldBe ""
      model.dependencies should contain allOf ("a.A" -> "a.B", "a.A" -> "other.C", "a.A" -> "unknown.D")
      model.usedNames shouldBe Map("a.A" -> Set("run", "stop"))
    }
  }

  "the library methods of a jar's classes" should {
    "be the names a class and its supertypes declare, and only its supertypes' for a class whose own members cannot be linked" in {
      // the fixture's `Corpus` returns a `Fence`, a class this jar does not hold
      val slack = "ratchets.bytecode.couplingfixture.slack"
      val jar = Files.createTempFile("library", ".jar")
      val out = new java.util.jar.JarOutputStream(Files.newOutputStream(jar))
      try {
        out.putNextEntry(new java.util.jar.JarEntry(s"${slack.replace('.', '/')}/Corpus.class"))
        out.write(CouplingFixtures.compiledFiles(slack).collectFirst { case ("Corpus.class", bytes) => bytes }.get)
        out.closeEntry()
      } finally out.close()
      val (methods, close) = DeadCodeAnalysis.libraryMethods(Seq(jar.toFile))
      try {
        methods(s"$slack.Corpus") should (contain("hashCode") and not contain "fenceOf")
        methods(s"$slack.Absent") shouldBe empty
      } finally close()
    }
  }
}
