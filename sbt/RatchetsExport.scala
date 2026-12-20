// The one piece of the ratchets library that runs inside a consumer's build: it writes what the compiler recorded about
// each module (Zinc's relations and APIs) to a plain file, so the measures read that file instead of Zinc's API, whose
// types differ between sbt 1 and sbt 2. Written in syntax both sbt 1 (Scala 2.12) and sbt 2 (Scala 3) compile: keep it
// that way (braces, `_` wildcards, no Scala-3-only or 2.12-only constructs) and keep it small.
//
// Consume: add this file to the build's `project/` sources (the submodule's `sbt/`), then `ratchetsExport` in any JVM
// module writes `<build root>/target/ratchets/<module id>.tsv`; `RatchetsExport.read(file)` reads one back.

package sbt.internal.inc {

  /** Zinc keeps `Relations.names` (the names each class uses) `private[inc]`. */
  object RatchetsUsedNames {
    def of(relations: Relations): Seq[(String, String)] =
      relations.names.toMultiMap.toSeq.flatMap { case (cls, used) => used.toSeq.map(u => cls -> u.name) }
  }
}

package ratchets.build {

  import sbt._
  import sbt.Keys._

  /** One module's compiler record, as `ratchetsExport` wrote it. Source paths are relative to the build root when the
    * source lies under it, else absolute; class files and class directories are absolute paths.
    */
  final case class ExportedModule(
      module: String,
      classDirectories: Seq[String],
      classes: Seq[(String, String)], // source path -> a class (source name) it defines
      products: Seq[(String, String)], // source path -> a class file compiled from it
      binaries: Seq[(String, String)], // class source name -> its binary name
      internalDependencies: Seq[(String, String)], // class -> class of this module it depends on (source names)
      externalDependencies: Seq[(String, String)], // class -> class of another module (binary name) it depends on
      abstractClasses: Set[String], // classes whose recorded API is a trait or abstract
      usedNames: Seq[(String, String)] // class -> a name it uses
  ) {
    /** In the export's (Zinc's) source order: a measure that keeps the first of several sees what Zinc's record gave. */
    lazy val classesBySource: Seq[(String, Seq[String])] = {
      val bySource = grouped(classes)
      classes.map(_._1).distinct.map(s => s -> bySource(s))
    }
    lazy val productsBySource: Map[String, Seq[String]] = grouped(products)
    lazy val binariesOf: Map[String, Seq[String]] = grouped(binaries)

    private def grouped(pairs: Seq[(String, String)]): Map[String, Seq[String]] =
      pairs.groupBy(_._1).map { case (k, v) => k -> v.map(_._2) }
  }

  object RatchetsExport extends AutoPlugin {
    override def trigger = allRequirements
    override def requires = plugins.JvmPlugin

    /** The first line of every export; `read` refuses any other. Bump it with any change to the rows. */
    val Format = "ratchets-export\t1"

    object autoImport {
      val ratchetsExport =
        taskKey[File]("write this module's Compile analysis to <build root>/target/ratchets/<module id>.tsv")
    }
    import autoImport._

    override def projectSettings = Seq(
      ratchetsExport := {
        val out = (ThisBuild / baseDirectory).value / "target" / "ratchets" / s"${thisProject.value.id}.tsv"
        write(
          out,
          thisProject.value.id,
          (ThisBuild / baseDirectory).value,
          (Compile / compile).value,
          fileConverter.value,
          Seq((Compile / classDirectory).value))
        out
      }
    )

    def write(
        out: File,
        module: String,
        root: File,
        compiled: xsbti.compile.CompileAnalysis,
        converter: xsbti.FileConverter,
        classDirectories: Seq[File]): Unit = {
      val analysis = compiled.asInstanceOf[sbt.internal.inc.Analysis]
      val relations = analysis.relations
      val prefix = root.getAbsolutePath + "/"
      def source(ref: xsbti.VirtualFileRef): String = {
        val id = ref.id
        if (id.startsWith("${BASE}/")) id.stripPrefix("${BASE}/")
        else if (id.startsWith(prefix)) id.stripPrefix(prefix)
        else converter.toPath(ref).toString
      }
      val sources = relations.classes.forwardMap.keys.toSeq
      val abstractClasses = analysis.apis.internal.toSeq.collect {
        case (name, analyzed) if isAbstract(analyzed.api().classApi()) => name
      }
      val rows: Seq[Seq[String]] =
        classDirectories.map(d => Seq("class-directory", d.getAbsolutePath)) ++
          sources.flatMap(s => relations.classes.forward(s).toSeq.map(c => Seq("class", source(s), c))) ++
          sources.flatMap(s => relations.products(s).toSeq.map(p => Seq("product", source(s), converter.toPath(p).toString))) ++
          relations.productClassName.all.toSeq.map { case (name, binary) => Seq("binary", name, binary) } ++
          relations.internalClassDep.all.toSeq.map { case (from, to) => Seq("internal", from, to) } ++
          relations.externalClassDep.all.toSeq.map { case (from, to) => Seq("external", from, to) } ++
          abstractClasses.map(c => Seq("abstract", c)) ++
          sbt.internal.inc.RatchetsUsedNames.of(relations).map { case (cls, name) => Seq("uses", cls, name) }
      val lines = rows.map { row =>
        row.foreach(v => if (v.exists(c => c == '\t' || c == '\n')) sys.error(s"ratchetsExport: $v holds a tab or newline"))
        row.mkString("\t")
      }
      val temporary = new File(out.getPath + ".tmp")
      // Zinc's own order, not sorted: a measure that keeps the first of several (a collaborator's example implementation)
      // then reads what it read from Zinc directly
      IO.writeLines(temporary, Format +: (Seq(s"module\t$module") ++ lines), IO.utf8)
      IO.move(temporary, out)
    }

    private def isAbstract(cls: xsbti.api.ClassLike): Boolean =
      cls.definitionType() == xsbti.api.DefinitionType.Trait || cls.modifiers().isAbstract

    def read(file: File): ExportedModule = {
      val lines = IO.readLines(file, IO.utf8)
      if (lines.headOption != Some(Format))
        sys.error(s"$file: not a $Format file (first line ${lines.headOption.getOrElse("<empty>")})")
      val rows = lines.drop(1).map(_.split("\t", -1).toSeq)
      def pairs(kind: String): Seq[(String, String)] = rows.collect { case Seq(`kind`, a, b) => a -> b }
      def singles(kind: String): Seq[String] = rows.collect { case Seq(`kind`, a) => a }
      val known = Set("module", "class-directory", "class", "product", "binary", "internal", "external", "abstract", "uses")
      rows.find(r => !known(r.head) || r.size != (if (Set("module", "class-directory", "abstract")(r.head)) 2 else 3))
        .foreach(r => sys.error(s"$file: malformed row ${r.mkString("\t")}"))
      val module = singles("module") match {
        case Seq(m) => m
        case other => sys.error(s"$file: expected one module row, got ${other.size}")
      }
      ExportedModule(
        module,
        singles("class-directory"),
        pairs("class"),
        pairs("product"),
        pairs("binary"),
        pairs("internal"),
        pairs("external"),
        singles("abstract").toSet,
        pairs("uses"))
    }
  }
}
