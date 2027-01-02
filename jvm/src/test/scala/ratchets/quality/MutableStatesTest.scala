package ratchets.quality

import java.nio.charset.StandardCharsets
import java.nio.file.{Files, Path, Paths}

import scala.jdk.CollectionConverters.*

import org.scalatest.matchers.should.Matchers
import org.scalatest.wordspec.AnyWordSpec
import ratchets.LibraryTree

/** The kinds against the compiler: MutableStateShapes is compiled with these tests, and the kinds must flag exactly the
  * lines it marks, reading its TASTy as the real measure reads a module's.
  */
class MutableStatesTest extends AnyWordSpec with Matchers {

  private def locationOf(type_ : Class[?]): Path = Paths.get(type_.getProtectionDomain.getCodeSource.getLocation.toURI)

  private val (root, fixturePath) = LibraryTree.locate("jvm/src/test/scala/ratchets/quality/MutableStateShapes.scala")

  private lazy val reading: TastyRules.Reading = {
    val directory = Files.createTempDirectory("mutable-state-shapes")
    for (name <- Seq("MutableStateShapes", "PerInstance", "PerInstanceCounter")) {
      val tasty = Option(getClass.getResourceAsStream(s"/ratchets/quality/$name.tasty"))
        .getOrElse(fail(s"no $name.tasty in the test classes"))
      try Files.copy(tasty, directory.resolve(s"$name.tasty"))
      finally tasty.close()
    }
    val module = ListAppends.Module("quality", Seq(directory), Seq(locationOf(MutableStateShapes.getClass), locationOf(classOf[List[?]])))
    TastyRules.read(root, Seq(module))
  }

  private def sourcePath: String = reading.objectStates.hits.headOption.map(_.path).getOrElse(fail("no hit"))

  private def lines: Seq[String] = Files.readAllLines(root.resolve(fixturePath), StandardCharsets.UTF_8).asScala.toSeq

  private def marked(mark: String): Seq[Int] =
    lines.zipWithIndex.collect { case (line, index) if line.trim.endsWith(s"// $mark") => index + 1 }

  private def lineOf(text: String): Int = lines.indexWhere(_.contains(text)) + 1

  "object-state" should {
    "flag exactly an object's vars and its mutable values written after they are built or open to other code, not its constants, immutable vals, private lookup tables, locals or a class's fields" in {
      marked("state") should have size 9
      reading.objectStates.hits.map(_.line) shouldBe marked("state")
    }

    "name the field, its type and what to do" in {
      reading.objectStates.hits.find(_.line == lineOf("private var lastSave")).map(_.call) shouldBe Some(
        "lastSave: Long: a var the whole JVM shares; hold it in an instance its owner creates, or make it immutable")
    }
  }

  "mutable-signature" should {
    "flag exactly the mutable parameters and results, an abstract member's but not its override's" in {
      marked("signature") should have size 6
      reading.mutableSignatures.map(_.hit.line).sorted.filterNot(_ == lineOf("def fill(")) shouldBe marked("signature")
    }

    "count a result by the method" in {
      reading.mutableSignatures.map(_.hit).find(_.line == lineOf("def fresh(")).map(_.call) shouldBe Some(
        "fresh answers Buffer[Int]: take and answer an immutable collection; keep the mutable one inside the method")
    }

    "leave a parameter mutable-sink counts to it, when that kind is on, and count it when it is off" in {
      val both = reading.heldOver(Set(ratchets.config.OptInKind.MutableSink, ratchets.config.OptInKind.MutableSignature), Set(sourcePath), Set.empty)
      both.rows.filter(_.startsWith("mutable-signature\t")) shouldBe Seq(s"mutable-signature\t$sourcePath\t6")
      both.rows.filter(_.startsWith("mutable-sink\t")) shouldBe Seq(s"mutable-sink\t$sourcePath\t1")
      val alone = reading.heldOver(Set(ratchets.config.OptInKind.MutableSignature), Set(sourcePath), Set.empty)
      alone.rows.filter(_.startsWith("mutable-signature\t")) shouldBe Seq(s"mutable-signature\t$sourcePath\t7")
    }

    "not count a type a `mutable-allowed` row names" in {
      val allowed = reading.heldOver(Set(ratchets.config.OptInKind.MutableSignature), Set(sourcePath), Set("Map", "Buffer"))
      allowed.rows.filter(_.startsWith("mutable-signature\t")) shouldBe Seq(s"mutable-signature\t$sourcePath\t5")
    }
  }

  "their rows" should {
    "count the production sources alone, with the floor and the limit, each kind on its own opt-in" in {
      val states = reading.heldOver(Set(ratchets.config.OptInKind.ObjectState), Set(sourcePath), Set.empty)
      states.rows.filter(_.contains("object-state")) shouldBe Seq(
        "scanned\tobject-state-tasty-files\t3",
        "limit\tobject-state\t0",
        s"object-state\t$sourcePath\t9")
      states.rows.filter(_.contains("mutable-signature")) shouldBe empty
      reading.heldOver(Set(ratchets.config.OptInKind.ObjectState), Set("other/Elsewhere.scala"), Set.empty).rows
        .filter(_.contains("object-state")) should have size 2
      states.explained.filter(_.startsWith(s"object-state\t$sourcePath\tfinding\t$sourcePath:")) should have size 9
    }
  }

  "the kinds" should {
    "be off without their opt-in rows, and write their floor and limit with them" in {
      val test = "class A\n"
      ReportedRows.of("object-state", "", test) shouldBe empty
      ReportedRows.of("object-state", "opt-in\tobject-state\tsingleton state is held in this repository\n", test) shouldBe
        Seq("scanned\tobject-state-tasty-files\t0", "limit\tobject-state\t0")
      ReportedRows.of("mutable-signature", "opt-in\tmutable-signature\tmutable signatures are held in this repository\n", test) shouldBe
        Seq("scanned\tmutable-signature-tasty-files\t0", "limit\tmutable-signature\t0")
    }
  }
}
