package ratchets.quality

import org.scalatest.LoneElement
import org.scalatest.flatspec.AnyFlatSpec
import org.scalatest.matchers.should.Matchers

/** A declared data table is read from the code: a member val of an object built only of literals, names, constructors,
 *  collections and the operators that build them is data; a def, a branch or a lambda anywhere in it is not, so logic
 *  can't hide in one. */
class DataTablesTest extends AnyFlatSpec with Matchers with LoneElement {

  private def verdict(member: String): DataTables.Verdict = {
    val text = s"package a\nobject Rows {\n  val Prefix = \"p\"\n$member\n  def lookup(k: String) = table.get(k)\n}\n"
    DataTables.of("A.scala", text, Set("A.scala:Rows.table")).loneElement
  }

  "a table of constructors, collections, strings and pairs" should "be data, its lines its whole val" in {
    val table = verdict(
      """  val table: Seq[(String, Row)] = Seq(
        |    "a" -> Row("one", s"$Prefix-x", 1, Some(Duration.ofSeconds(5))).mirror("why " + "more"),
        |    "b" -> Row(name = "two", tags = Set("x", "y") ++ Set("z"), 2L, None),
        |    "c" -> Row("three",
        |      "stripped".stripMargin, 3, None),
        |  )""".stripMargin)
    table.isData shouldBe true
    (table.startLine, table.endLine) shouldBe (4, 9)
  }

  "a table holding a def" should "not be data, naming the line" in {
    verdict("  val table = {\n    def row(s: String) = s\n    Seq(row(\"a\"))\n  }").offence shouldBe Some(4)
  }

  "a table holding a branch" should "not be data" in {
    verdict("  val table = Seq(\n    if (Prefix.isEmpty) \"a\" else \"b\"\n  )").offence shouldBe Some(5)
    verdict("  val table = Prefix match { case \"p\" => Seq(1); case _ => Nil }").offence shouldBe Some(4)
  }

  "a table holding a lambda" should "not be data" in {
    verdict("  val table = Seq(\"a\", \"b\")\n    .map(_.trim)").isData shouldBe false
    verdict("  val table = Seq(\"a\").map(s => s -> s.length)").isData shouldBe false
  }

  "a table holding a call that reads or runs something" should "not be data, whatever its arguments" in {
    verdict("  val table = Seq(Files.readString(path))").isData shouldBe false
    verdict("  val table = Seq(Files.readString(\"rows.txt\"))").isData shouldBe false
    verdict("  val table = Seq(Files.readString(Paths.get(\"rows.txt\")))").isData shouldBe false
    verdict("  val table = Row(\"a\", System.getenv(\"HOME\"))").isData shouldBe false
  }

  "a value factory of literals" should "stay data" in {
    verdict("  val table = Seq(Row(Duration.ofSeconds(5), Duration.ofMillis(1400), HttpClient.Version.HTTP_2, Locale.forLanguageTag(\"pl\")))").isData shouldBe true
    verdict("  val table = Seq(Row(\"a\").record.note(Prefix, \"x\" + \"y\"))").isData shouldBe true
  }

  "a value factory of a negated literal" should "be no data, naming the line of the negation, not the factory's" in {
    verdict("  val table = Seq(\n    Duration.ofSeconds(\n      -(5)))").offence shouldBe Some(6)
  }

  "a key naming a def, or no member" should "have no verdict" in {
    DataTables.of("A.scala", "object Rows { def table = Seq(1) }", Set("A.scala:Rows.table", "A.scala:Rows.gone")) shouldBe Nil
  }

  "a val binding a pattern of several names" should "name no table" in {
    DataTables.of("A.scala", "object Rows { val (first, second) = (Seq(1), Seq(2)) }", Set("A.scala:Rows.first")) shouldBe Nil
  }

  "the declared tables" should "be the table rows of the one exception table, a row off its shape left to the check" in {
    val root = java.nio.file.Files.createTempDirectory("data-tables")
    val file = root.resolve(DataTables.DeclaredPath)
    java.nio.file.Files.createDirectories(file.getParent)
    java.nio.file.Files.writeString(file, Seq("# header", "table\tA.scala:Rows.table\t2026-11-22\tper-host rows: read by the pacer, hand-written",
      "other\tB.scala:Rows.x\t2026-11-22\tnot a table: another kind", "table\tC.scala:Rows.old").mkString("\n"))
    DataTables.declared(root) shouldBe Set("A.scala:Rows.table")
    DataTables.declared(root.resolve("nowhere")) shouldBe Set.empty[String]
  }

  "a table of a nested object" should "be found under its owners, a class's and a trait's included" in {
    val text =
      """object Outer {
        |  class Inner {
        |    object Deep { val table = Seq("a") }
        |  }
        |  trait Holder {
        |    object Shelf { val table = Seq("b") }
        |  }
        |}
        |""".stripMargin
    val verdicts = DataTables.of("A.scala", text, Set("A.scala:Outer.Inner.Deep.table", "A.scala:Outer.Holder.Shelf.table"))
    verdicts.map(v => v.key -> v.isData).toMap shouldBe
      Map("A.scala:Outer.Inner.Deep.table" -> true, "A.scala:Outer.Holder.Shelf.table" -> true)
  }

  "a call the table reads as data or not by its callee" should "follow the callee's name, its type arguments and its arguments" in {
    verdict("  val table = Set[String](\"a\", \"b\")").isData shouldBe true
    verdict("  val table = Seq(Duration.ofSeconds(5 + 1))").isData shouldBe true
    verdict("  val table = Seq(Duration.ofSeconds(-5))").isData shouldBe true
    verdict("  val table = Seq(Duration.ofSeconds(Prefix.length))").isData shouldBe false
    verdict("  val table = Seq(Duration.ofSeconds(Prefix.length + 1))").isData shouldBe false
    verdict("  val table = Seq(compute(1))").isData shouldBe false
    verdict("  val table = Seq(compute(1)(2))").isData shouldBe false
    verdict("  val table = Seq(Prefix.trim)").isData shouldBe true
  }
}
