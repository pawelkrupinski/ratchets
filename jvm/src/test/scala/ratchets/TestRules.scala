package ratchets

import ratchets.config.{Knowledge, MeasureRules}

/** The measure rules the specs measure under: every framework profile the fixtures use enabled, and the layout rows
  * (excluded and test-kit modules, wire sources, a process identity) the fixtures' module names stand for.
  */
object TestRules {

  val Profiles: Seq[String] = Seq(
    "zio", "quill", "hikari", "caffeine", "prometheus", "micrometer", "slf4j", "scala-logging", "logback", "sttp3", "sttp4",
    "tapir", "pekko", "web3j", "tron-trident", "grpc", "bitcoin-s", "aws-sdk", "auth0", "quartz", "flyway", "sentry", "mail",
    "xchange", "resilience4j", "typesafe-config", "pureconfig")

  /** Rules with the layout rows of the fixtures' modules and every profile. */
  val Everything: MeasureRules = MeasureRules(
    rootPackage = Some("org.example"),
    controllerType = None,
    routeInterpreter = None,
    noAuthRouteInterpreter = None,
    profiles = Profiles,
    excludedModules = Seq("common_test", "quality"),
    testKitModules = Seq("common_test"),
    wireModuleSuffixes = Seq("_endpoints"),
    wirePathContains = Seq("/endpoints/"),
    wirePathSuffixes = Seq("Endpoints.scala"),
    notEntityIdNames = Set("instanceId"),
    totalGetHolders = Seq("SerialRunner"))

  val knowledge: Knowledge = Everything.knowledge
}
