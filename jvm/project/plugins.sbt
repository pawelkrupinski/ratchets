// sbt 2 caches task results and wants them serialisable: the export plugin (../sbt/RatchetsExport.scala) returns Files. Opt the build out of
// the default task cache, as a consumer build does (sbt/sbt#7658).
Compile / scalacOptions += "-Xmacro-settings:sbt:no-default-task-cache"
