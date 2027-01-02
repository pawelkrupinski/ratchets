package ratchets.quality

import java.nio.charset.StandardCharsets
import java.nio.file.{Files, Path, Paths}

import scala.jdk.CollectionConverters.*

import org.scalatest.matchers.should.Matchers
import org.scalatest.wordspec.AnyWordSpec
import ratchets.LibraryTree

/** The kinds against the compiler: PassThroughShapes is compiled with these tests, and the measure reads its TASTy as the
  * real measure reads a module's.
  */
class PassThroughsTest extends AnyWordSpec with Matchers {

  private def locationOf(type_ : Class[?]): Path = Paths.get(type_.getProtectionDomain.getCodeSource.getLocation.toURI)

  private val (root, fixturePath) = LibraryTree.locate("jvm/src/test/scala/ratchets/quality/PassThroughShapes.scala")

  private lazy val facts: PassThroughs.Facts = {
    val directory = Files.createTempDirectory("pass-through-shapes")
    val tasty = Option(getClass.getResourceAsStream("/ratchets/quality/PassThroughShapes.tasty"))
      .getOrElse(fail("no PassThroughShapes.tasty in the test classes"))
    try Files.copy(tasty, directory.resolve("PassThroughShapes.tasty"))
    finally tasty.close()
    val module = ListAppends.Module("quality", Seq(directory), Seq(locationOf(PassThroughShapes.getClass), locationOf(classOf[List[?]])))
    TastyRules.read(root, Seq(module)).passThrough
  }

  /** The fixture's path as the compiled code names it. */
  private lazy val sourcePath: String = facts.methods.headOption.map(_.path).getOrElse(fail("no method read"))

  private def production: Set[String] = Set(sourcePath)

  private def measured(limits: PassThroughs.Limits = PassThroughs.Limits.Default): PassThroughs.Measured =
    PassThroughs.measure(facts, production, limits)

  private def lineOf(text: String): Int =
    Files.readAllLines(root.resolve(fixturePath), StandardCharsets.UTF_8).asScala.indexWhere(_.contains(text)) + 1

  private def heads(kind: String, limits: PassThroughs.Limits = PassThroughs.Limits.Default): Seq[Int] =
    measured(limits).chains.filter(_.kind == kind).map(_.line)

  "the context kind" should {
    "flag a `using` value and a clock value passed on unread through two or more methods, at the chain's head" in {
      heads(PassThroughs.ContextKind) shouldBe Seq(lineOf("def handle("), lineOf("def due("))
    }
  }

  "the chain kind" should {
    "flag a value passed through four methods that each do work of their own" in {
      heads(PassThroughs.ChainKind) shouldBe Seq(lineOf("def page("), lineOf("def run("))
    }

    "not count a thin wrapper, a method whose one parameter is its subject, nor a chain of three" in {
      val flagged = measured().chains.map(_.line).toSet
      Seq("def open(", "def openIn(", "def parse(", "def short(", "def serve(").map(lineOf).filter(flagged) shouldBe empty
    }

    "count a chain both kinds catch once, as context" in {
      measured().chains.count(_.line == lineOf("def due(")) shouldBe 1
    }

    "name the parameter, its type, the methods and the remedy" in {
      val page = measured().chains.find(_.line == lineOf("def page(")).getOrElse(fail("no page chain"))
      page.what should startWith("url: String: passed on unread through 4 methods (PassThroughShapes$.page -> ")
    }
  }

  "its facts" should {
    "key each method once, the methods of two anonymous classes of one scope apart" in {
      val helpers = facts.methods.filter(m => m.name.endsWith(".helper") && m.shape == PassThroughs.Shape.Override)
      helpers should have size 2
      helpers.map(_.key).distinct should have size 2
    }
  }

  "the type kind" should {
    val low = PassThroughs.Limits.Default.copy(typeScore = 3)

    "find a type that more methods pass on than read, past the score and the ratio" in {
      measured(low).types.map(_.shown) shouldBe Seq("String", "Instant", "Settings")
      measured().types shouldBe empty
    }

    "leave a found type's chains to its type row" in {
      heads(PassThroughs.ChainKind, low) shouldBe empty
      heads(PassThroughs.ContextKind, low) shouldBe Seq(lineOf("def handle("))
    }

    "rank every type in the report, found or not" in {
      val settings = measured().ranked.find(_.shown == "Settings").getOrElse(fail("Settings not ranked"))
      (settings.forwarding, settings.reading) shouldBe ((4, 1))
    }
  }

  "its rows" should {
    "write the floor, the three limits, a type row and a row per source holding a chain" in {
      val path = sourcePath
      PassThroughs.rows(measured(PassThroughs.Limits.Default.copy(typeScore = 3)), 1) shouldBe Seq(
        "scanned\tpass-through-tasty-files\t1",
        "limit\tpass-through-type\t0",
        "limit\tpass-through-context\t0",
        "limit\tpass-through-chain\t0",
        "pass-through-type\tString\t18",
        "pass-through-type\tInstant\t4",
        "pass-through-type\tSettings\t4",
        s"pass-through-context\t$path\t1")
      PassThroughs.rows(measured(), 1).filter(_.startsWith("pass-through-chain\t")) shouldBe Seq(s"pass-through-chain\t$path\t2")
    }

    "hold the production sources alone" in {
      PassThroughs.measure(facts, Set("other/Elsewhere.scala"), PassThroughs.Limits.Default).chains shouldBe empty
    }
  }

  "its explanation and report" should {
    "give a line a finding, naming where to look" in {
      val lines = PassThroughs.explained(measured(PassThroughs.Limits.Default.copy(typeScore = 3)))
      lines should contain(
        s"pass-through-type\tSettings\tfinding\t$sourcePath:${lineOf("def run(")}\tSettings: passed on unread by 4 methods, read by 1: " +
          "hold it in the objects that read it, or pass what they need")
      lines.filter(_.startsWith(s"pass-through-context\t$sourcePath\tfinding\t$sourcePath:${lineOf("def handle(")}\ttrace: Trace: ")) should have size 1
    }

    "rank every type more methods pass on than read" in {
      val report = PassThroughs.report(measured(), PassThroughs.Limits.Default)
      report should contain("## Pass-through by type")
      report should contain("| `Settings` | 4 | 1 | 3 | 0.80 |")
      PassThroughs.report(PassThroughs.Measured(Nil, Nil, Nil), PassThroughs.Limits.Default) shouldBe empty
    }
  }

  "the kind" should {
    "be off without its opt-in row, and write its floor and limits with it" in {
      val test = "class A\n"
      ReportedRows.of("pass-through", "", test) shouldBe empty
      ReportedRows.of("pass-through", "opt-in\tpass-through\tvalues passed on unread are held in this repository\n", test) shouldBe
        Seq(
          "scanned\tpass-through-tasty-files\t0",
          "limit\tpass-through-type\t0",
          "limit\tpass-through-context\t0",
          "limit\tpass-through-chain\t0")
    }
  }
}
