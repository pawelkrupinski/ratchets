// The fixture whose `lint / ratchetsWarnings` wrote ../root.lint.warnings.tsv (test_scala_warnings.py replays it): run
// `sbt --batch "compile; Lint/ratchetsWarnings"` here (sbt 2.1.2, needs the network once for WartRemover), then copy
// target/ratchets/root.lint.warnings.tsv up a directory. The export plugin is the library's own source, as a consumer compiles it.
addSbtPlugin("org.wartremover" % "sbt-wartremover" % "3.6.3")
Compile / unmanagedSourceDirectories += baseDirectory.value / ".." / ".." / ".." / ".." / ".." / ".." / "sbt"
// sbt 2 caches task results and wants them serialisable: the export plugin returns Files (as jvm/project/plugins.sbt says)
Compile / scalacOptions += "-Xmacro-settings:sbt:no-default-task-cache"
