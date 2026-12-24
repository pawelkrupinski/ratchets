// The README's worked wiring: every compile keeps -Werror; a `lint` configuration compiles the same sources a second time,
// into its own classes and Zinc analysis, with the ratcheted lints on as warnings, and `Lint / ratchetsWarnings` writes them.
import ratchets.build.RatchetsExport

lazy val Lint = config("lint").extend(Compile)

val lints = Seq("-Wunused:all", "-Wvalue-discard", "-Wnonunit-statement", "-Wsafe-init")
val warts = Seq(Wart.OptionPartial, Wart.IterableOps, Wart.TryPartial, Wart.Null, Wart.Var, Wart.Return, Wart.Throw,
  Wart.AsInstanceOf, Wart.IsInstanceOf, Wart.NonUnitStatements, Wart.StringPlusAny, Wart.DefaultArguments, Wart.Any,
  Wart.ToString, Wart.PlatformDefault, Wart.Equals)

lazy val root = (project in file("."))
  .configs(Lint)
  .settings(
    scalaVersion := "3.10.1",
    scalacOptions += "-Werror",
    inConfig(Lint)(Defaults.compileSettings),
    Lint / sourceDirectories := (Compile / sourceDirectories).value,
    Lint / unmanagedSourceDirectories := (Compile / unmanagedSourceDirectories).value,
    Lint / scalacOptions := (Compile / scalacOptions).value.filterNot(_ == "-Werror") ++ lints,
    Lint / compile / wartremoverWarnings ++= warts,
    RatchetsExport.warningsIn(Lint)
  )
