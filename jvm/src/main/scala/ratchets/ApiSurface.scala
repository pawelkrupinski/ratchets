package ratchets

import java.nio.charset.StandardCharsets
import java.nio.file.{Files, Path, Paths}
import java.security.MessageDigest
import scala.jdk.CollectionConverters.*
import scala.meta.*
import scala.meta.inputs.Input
import scala.meta.parsers.Parse
import scala.meta.prettyprinters.XtensionSyntax

/** THE PUBLIC SURFACE OF THE LIBRARY'S SCALA, one line per public member, for `python3 -m ratchets.api_guard`: a consumer's own
  * specs call these objects directly, so moving or reshaping one is a break that must be announced.
  *
  * ratchets.ApiSurface --root <directory of scala sources> --out <file>
  *
  * writes `jvm <package>.<Owner>.<member>(<parameter types>): <result type>` (`_` where the source leaves the result to inference),
  * `jvm <package>.<Owner> <kind>` for each object, class, trait and enum (`<Name> type`, `<Name> given` and `<Name> case` for a type
  * member, a given and an enum case), and `<init>` for a constructor, read from the source with
  * scalameta, so no compile is needed and the lines are the same on every machine. A member marked `private` or `private[x]` is not
  * public and is left out, as is everything inside one: that is how a member is marked as internal. The first line is
  * [[SourcesHeader]].
  */
object ApiSurface {

  /** The first line of the output: `# sources <fingerprint>`, which `api_guard` recomputes from the tree, so a surface written from older
    * sources is refused rather than trusted. */
  val SourcesHeader = "# sources"

  def main(args: Array[String]): Unit = {
    val options = args.grouped(2).collect { case Array(flag, value) => flag -> value }.toMap
    val root = Paths.get(options.getOrElse("--root", usage()))
    val out = Paths.get(options.getOrElse("--out", usage()))
    val sources = Files.walk(root).iterator().asScala.filter(_.toString.endsWith(".scala")).toSeq.sortBy(_.toString)
    val lines = sources.flatMap(path => of(path.toString, read(path)).fold(why => sys.error(why), identity))
    val header = s"$SourcesHeader ${fingerprint(root, sources)}"
    Files.write(out, (header +: lines.sorted.distinct).map(line => s"$line\n").mkString.getBytes(StandardCharsets.UTF_8))
    println(s"api surface: ${lines.size} lines of ${sources.size} sources to $out")
  }

  /** The public lines of one source's text, or why it does not parse. */
  def of(path: String, text: String): Either[String, Seq[String]] =
    Parse
      .parseSource(Input.VirtualFile(path, text), dialects.Scala3)
      .toEither
      .left
      .map(error => s"$path:${error.pos.startLine + 1}: ${error.message}")
      .map(source => visit(source.stats, ""))

  /** SHA-256 over each source's path from the root and bytes, in path order (`api_guard.sources_fingerprint` computes the same). */
  private def fingerprint(root: Path, sources: Seq[Path]): String = {
    val digest = MessageDigest.getInstance("SHA-256")
    sources.foreach { path =>
      digest.update(root.relativize(path).toString.getBytes(StandardCharsets.UTF_8))
      digest.update(0.toByte)
      digest.update(Files.readAllBytes(path))
      digest.update(0.toByte)
    }
    digest.digest().map(byte => f"$byte%02x").mkString
  }

  private def usage(): Nothing = sys.error("ApiSurface --root <directory of scala sources> --out <file>")

  private def read(path: Path): String = new String(Files.readAllBytes(path), StandardCharsets.UTF_8)

  private def visit(stats: List[Stat], owner: String): Seq[String] = stats.flatMap(visitOne(_, owner))

  private def visitOne(stat: Stat, owner: String): Seq[String] = stat match {
    case p: Pkg                                   => visit(p.body.stats, dotted(owner, p.ref.syntax))
    case t: Defn.Object if isPublic(t.mods)       => typeLines(owner, t.name.value, "object", "", t.templ)
    case t: Defn.Trait if isPublic(t.mods)        => typeLines(owner, t.name.value, "trait", tparams(t.tparamClause), t.templ)
    case t: Defn.Enum if isPublic(t.mods)         => typeLines(owner, t.name.value, "enum", tparams(t.tparamClause), t.templ) ++ constructor(dotted(owner, t.name.value), t.ctor)
    case t: Defn.Class if isPublic(t.mods)        =>
      val kind = if (t.mods.exists(_.isInstanceOf[Mod.Case])) "case class" else "class"
      typeLines(owner, t.name.value, kind, tparams(t.tparamClause), t.templ) ++ constructor(dotted(owner, t.name.value), t.ctor)
    case d: Defn.Def if isPublic(d.mods)          => Seq(line(owner, d.name.value + groups(d.paramClauseGroups) + ": " + result(d.decltpe)))
    case d: Decl.Def if isPublic(d.mods)          => Seq(line(owner, d.name.value + groups(d.paramClauseGroups) + ": " + result(Some(d.decltpe))))
    case v: Defn.Val if isPublic(v.mods)          => v.pats.map(pattern => line(owner, pattern.syntax + ": " + result(v.decltpe)))
    case v: Defn.Var if isPublic(v.mods)          => v.pats.map(pattern => line(owner, pattern.syntax + ": " + result(v.decltpe)))
    case v: Decl.Val if isPublic(v.mods)          => v.pats.map(pattern => line(owner, pattern.syntax + ": " + result(Some(v.decltpe))))
    case v: Decl.Var if isPublic(v.mods)          => v.pats.map(pattern => line(owner, pattern.syntax + ": " + result(Some(v.decltpe))))
    case t: Defn.Type if isPublic(t.mods)         => Seq(line(owner, t.name.value + tparams(t.tparamClause) + " type = " + flat(t.body.syntax)))
    case t: Decl.Type if isPublic(t.mods)         => Seq(line(owner, t.name.value + tparams(t.tparamClause) + " type"))
    case g: Defn.GivenAlias if isPublic(g.mods)   => Seq(line(owner, g.name.syntax + groups(g.paramClauseGroups) + " given: " + flat(g.decltpe.syntax)))
    case g: Defn.Given if isPublic(g.mods)        => Seq(line(owner, g.name.syntax + " given: " + g.templ.inits.map(init => flat(init.tpe.syntax)).mkString(" with ")))
    case c: Defn.EnumCase if isPublic(c.mods)     => Seq(line(owner, c.name.value + " case")) ++ constructor(dotted(owner, c.name.value), c.ctor)
    case c: Defn.RepeatedEnumCase                 => c.cases.map(name => line(owner, name.value + " case"))
    case e: Defn.ExtensionGroup                   => visitBody(e.body, owner)
    case _                                        => Nil
  }

  private def visitBody(body: Stat, owner: String): Seq[String] = body match {
    case block: Term.Block => visit(block.stats, owner)
    case single            => visitOne(single, owner)
  }

  /** The type's own line, then its members (an object's under `Owner.Name`). */
  private def typeLines(owner: String, name: String, kind: String, typeParams: String, template: Template): Seq[String] = {
    val here = dotted(owner, name)
    val parents = template.inits.map(init => flat(init.syntax))
    val extending = if (parents.isEmpty) "" else " extends " + parents.mkString(" with ")
    s"jvm $here$typeParams $kind$extending" +: visit(template.body.stats, here)
  }

  private def constructor(owner: String, ctor: Ctor.Primary): Seq[String] =
    Seq(line(owner, "<init>" + ctor.paramClauses.map(clause).mkString))

  private def groups(groups: List[Member.ParamClauseGroup]): String =
    groups.map(group => tparams(group.tparamClause) + group.paramClauses.map(clause).mkString).mkString

  private def tparams(clause: Type.ParamClause): String =
    if (clause.values.isEmpty) "" else clause.values.map(param => flat(param.syntax)).mkString("[", ", ", "]")

  /** One parameter list: names and types, a default shown as `= _` (the value is not API, having one is). */
  private def clause(clause: Term.ParamClause): String = {
    val kind = clause.mod.fold("")(mod => flat(mod.syntax) + " ")
    clause.values.map(parameter).mkString("(", ", ", ")") match {
      case list if kind.isEmpty => list
      case list                 => "(" + kind + list.drop(1)
    }
  }

  private def parameter(param: Term.Param): String = {
    val field = param.mods.collect { case mod @ (_: Mod.ValParam | _: Mod.VarParam) => flat(mod.syntax) + " " }.mkString
    val default = if (param.default.isDefined) " = _" else ""
    s"$field${param.name.value}: ${result(param.decltpe)}$default"
  }

  private def result(tpe: Option[Type]): String = tpe.fold("_")(t => flat(t.syntax))

  private def isPublic(mods: List[Mod]): Boolean = !mods.exists(_.isInstanceOf[Mod.Private])

  private def line(owner: String, member: String): String = s"jvm ${dotted(owner, member)}"

  private def dotted(owner: String, name: String): String = if (owner.isEmpty) name else s"$owner.$name"

  private def flat(text: String): String = text.trim.replaceAll("\\s+", " ")
}
