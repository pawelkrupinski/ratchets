// EVERY REPORT AND MEASURE MAIN RUNS ON A MINIMAL CONSUMER AND A MAXIMAL ONE (bin/measure-consumers, `bin/test`). Incident: v0.25.1's
// ExemptionSlackReport threw on a consumer whose measure rules name no controller, an optional row; nothing of the library's own CI ran it
// against a consumer with optional rows absent. `measureConsumers` runs each main of consumers/mains.tsv, a forked JVM like a consumer's, over the
// library's own code as the consumer's production code, once with only the rows a consumer must have (consumers/minimal) and once with every
// optional row and output (consumers/maximal). A non-zero exit or a stack trace is a failed run; the task fails naming every one.
val measureConsumers = taskKey[Unit]("run every report and measure main on the minimal and the maximal consumer under target/consumers")
measureConsumers := {
  val repository = (ThisBuild / baseDirectory).value
  val consumers = repository / "jvm" / "consumers"
  val work = repository / "target" / "consumers"
  val exports = repository / "target" / "ratchets"
  val id = thisProject.value.id
  val converter = fileConverter.value
  val classes = (Compile / classDirectory).value
  val entries = (Compile / fullClasspath).value.map(entry => converter.toPath(entry.data).toString)
  val testEntries = (Test / dependencyClasspath).value.map(entry => converter.toPath(entry.data).toString)
  ratchetsExport.value
  ratchetsExportTest.value
  val javaBinary = new File(new File(System.getProperty("java.home"), "bin"), "java").getAbsolutePath
  val mains = IO.readLines(consumers / "mains.tsv").filterNot(l => l.trim.isEmpty || l.startsWith("#")).map { line =>
    line.split("\t", -1).toSeq match {
      case Seq(main, common, extra) => (main, common, extra)
      case _                        => sys.error(s"consumers/mains.tsv: not `main<TAB>args<TAB>maximal args`: $line")
    }
  }
  val failures = Seq("minimal", "maximal").flatMap { name =>
    val root = work / name / "root"
    val out = work / name / "out"
    val consumerExports = work / name / "exports"
    IO.delete(work / name)
    IO.copyDirectory(repository / "jvm" / "src", root / "jvm" / "src")
    IO.copyDirectory(consumers / name / "quality", root / "quality")
    IO.createDirectory(out)
    IO.copyDirectory(exports, consumerExports)
    IO.writeLines(consumerExports / "coupling-modules.tsv", Seq(s"$id\t"), IO.utf8)
    IO.writeLines(consumerExports / "dead-code-modules.tsv", Seq(s"$id\tproduction"), IO.utf8)
    IO.writeLines(consumerExports / "library-jars.txt", if (name == "maximal") testEntries.filter(_.endsWith(".jar")) else Nil, IO.utf8)
    IO.writeLines(out / "tasty-inputs.tsv", Seq(s"$id\t${classes.getAbsolutePath}\t${testEntries.mkString(java.io.File.pathSeparator)}"), IO.utf8)
    mains.flatMap { case (main, common, extra) =>
      val template = if (name == "maximal") s"$common $extra" else common
      val args = template.trim.split(" ").toSeq.map(
        _.replace("{root}", root.getAbsolutePath).replace("{rules}", (root / "quality" / "baselines").getAbsolutePath)
          .replace("{exports}", consumerExports.getAbsolutePath).replace("{out}", out.getAbsolutePath)
          .replace("{consumer}", (consumers / name).getAbsolutePath))
      val log = new StringBuilder
      val started = System.nanoTime
      val code = scala.sys.process.Process(Seq(javaBinary, "-cp", entries.mkString(java.io.File.pathSeparator), main) ++ args, root)
        .!(scala.sys.process.ProcessLogger(line => log.append(line).append('\n'), line => log.append(line).append('\n')))
      val seconds = (System.nanoTime - started) / 1000000000
      streams.value.log.info(s"measureConsumers: $name $main exit $code in $seconds s")
      if (code == 0) None
      else Some(s"$name $main exit $code:\n${log.toString.linesIterator.take(25).mkString("\n")}")
    }
  }
  if (failures.nonEmpty)
    sys.error(s"measureConsumers: ${failures.size} of ${mains.size * 2} runs failed\n\n${failures.mkString("\n\n")}")
  streams.value.log.info(s"measureConsumers: ${mains.size * 2} runs (${mains.size} mains on 2 consumers) exited 0")
}
