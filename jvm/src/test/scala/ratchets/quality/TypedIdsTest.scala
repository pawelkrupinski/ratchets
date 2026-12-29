package ratchets.quality

import ratchets.TestRules
import scala.meta.transversers.XtensionCollectionLikeUI
import org.scalatest.matchers.should.Matchers
import org.scalatest.wordspec.AnyWordSpec

/** The string ids, one shape each that counts and its twin that does not. The
  * shapes core's hand-classified sample showed are no typing choice of the code (wire, database row, configuration, a
  * process's own identity) each have the pair: the shape that must not count and the one in a service that must.
  */
class TypedIdsTest extends AnyWordSpec with Matchers {

  private val Service = "api/src/main/scala/org/example/api/withdrawals/Service.scala"

  private def serialised(source: String): Set[String] =
    TypedIds.serialised(MethodMeasures.parse(Service, source).fold(fail(_), identity))

  private def found(source: String, path: String = Service): Seq[String] =
    TypedIds.of(path, MethodMeasures.parse(path, source).fold(fail(_), identity), TestRules.Everything).map(_.what)

  "a parameter naming an id" should {
    "count when declared a bare String, Int or Long, or a collection of one" in {
      found("object O { def f(walletId: String, txId: Int, runId: Long): Unit = () }") shouldBe
        Seq("walletId: String", "txId: Int", "runId: Long")
      found(
        "object O { def f(walletIds: Seq[String], clientIds: Set[String], externalId: Option[String], ids: String*): Unit = () }") shouldBe
        Seq("walletIds: Seq[String]", "clientIds: Set[String]", "externalId: Option[String]")
      found("object O { def f(venueIds: String*): Unit = () }") shouldBe Seq("venueIds: String*")
    }

    "not count when typed, or when the name is no id" in {
      found(
        "object O { def f(walletId: WalletId, walletIds: Seq[WalletId], byWalletId: Map[String, Int]): Unit = () }") shouldBe empty
      Seq("walletId", "txIds", "chain2Id").filterNot(TypedIds.isIdName) shouldBe empty
      Seq("id", "ids", "uuid", "paid", "valid", "Id", "walletIdText").filter(TypedIds.isIdName) shouldBe empty
    }

    "count a constructor's, an abstract def's and a lambda's, but not an override def's" in {
      found("final case class Hot(walletId: String, title: String)") shouldBe Seq("walletId: String")
      found("trait Repo { def find(walletId: String): Option[Int] }") shouldBe Seq("walletId: String")
      found("object O { val f = (walletId: String) => walletId.length }") shouldBe Seq("walletId: String")
      found("class Impl extends Repo { override def find(walletId: String): Option[Int] = None }") shouldBe empty
    }
  }

  "a name given as an `id-name` rule" should {
    "count as an id, the way a name ending in `Id` does, and only that exact name" in {
      val slugs = TestRules.Everything.copy(idNames = Set("citySlug"))
      def slugFound(source: String): Seq[String] =
        TypedIds.of(Service, MethodMeasures.parse(Service, source).fold(fail(_), identity), slugs).map(_.what)
      slugFound("object O { def f(citySlug: String, slug: String): Unit = () }") shouldBe Seq("citySlug: String")
      found("object O { def f(citySlug: String): Unit = () }") shouldBe empty
    }
  }

  "a field naming an id" should {
    "count when declared a bare type, not when inferred or overriding" in {
      found("trait T { def x: Int; val walletId: String; var runId: Long }") shouldBe Seq(
        "walletId: String",
        "runId: Long")
      found("object O { val walletId: String = \"w1\"; val txId = 3 }") shouldBe Seq("walletId: String")
      found("class C extends T { override val walletId: String = \"w1\" }") shouldBe empty
    }
  }

  "a wire shape" should {
    val body = "final case class WithdrawalPlan(walletId: String, externalId: Option[String])"

    "not count in an endpoint module, package or file, where the field is the wire's text" in {
      found(body, "wallet_endpoints/src/main/scala/org/example/wallet/Views.scala") shouldBe empty
      found(body, "api/src/main/scala/org/example/api/payouts/endpoints/Views.scala") shouldBe empty
      found(body, "api/src/main/scala/org/example/api/payouts/PayoutEndpoints.scala") shouldBe empty
    }

    "count the same case class in a service, and a method of an endpoint file" in {
      found(body) shouldBe Seq("walletId: String", "externalId: Option[String]")
      found(
        "object E { def f(walletId: String): Unit = () }",
        "api/src/main/scala/org/example/api/payouts/PayoutEndpoints.scala") shouldBe
        Seq("walletId: String")
    }
  }

  "a database row or a configuration" should {
    "not count as a case class named Row, Record, Config or Settings" in {
      found("private[repo] case class RecordedRow(externalId: Option[String], walletId: String)") shouldBe empty
      found("case class AlchemyRecord(notificationId: String)") shouldBe empty
      found("case class AmlConfig(accessId: String)") shouldBe empty
      found("case class MailSettings(senderId: String)") shouldBe empty
    }

    "count a domain case class and a plain class of the same fields" in {
      found("case class RecordedTurn(externalId: Option[String])") shouldBe Seq("externalId: Option[String]")
      found("class RecordedRow(externalId: String)") shouldBe Seq("externalId: String")
    }
  }

  "a derived codec named through a package" should {
    "serialise the class whether the codec type, the derive call or its type argument is qualified, and no other shape" in {
      serialised("final class Event; object O { val c = io.circe.generic.auto.deriveCodec[pkg.Event] }") shouldBe
        Set("Event")
      serialised("final class Event; object O { val c: circe.Codec[Event] = x.deriveCodec }") shouldBe
        Set("Event")
      serialised("object O { val c = f(x)[Event]; val d: (Event, Int) = pair }") shouldBe
        Set.empty[String]
      serialised("final class Event; object O { val c = deriveCodec[List[Event]] }") shouldBe Set.empty[String]
    }

    "count a qualified collection of ids and leave out a collection the type projection names" in {
      found("object O { def f(walletIds: scala.collection.immutable.Seq[String]): Unit = () }") should have size 1
      found("object O { def f(walletIds: Outer#Seq[String]): Unit = () }") shouldBe empty
    }
  }

  "a case class given a derived codec" should {
    "not count whichever way the codec is derived or declared, where the same class without one does" in {
      found(
        "final case class Event(walletId: String); object Event { implicit val codec: Codec[Event] = deriveCodec }") shouldBe empty
      found("final case class Event(walletId: String); object Event { val c = deriveCodec[Event] }") shouldBe empty
      found(
        "final case class Event(walletId: String); object Event { given Codec[Event] = deriveCodec }") shouldBe empty
      found(
        "final case class Event(walletId: String); object Event { given Schema[Event] = Schema.derived[Event] }") shouldBe empty
      found("final case class Event(walletId: String) derives ConfigReader") shouldBe empty
      found("final case class Event(walletId: String); object Event { val c = deriveCodec[Other] }") shouldBe Seq(
        "walletId: String")
      found(
        "final case class Event(walletId: String); object Event { implicit val codec: Codec[Event] = custom }") shouldBe
        Seq("walletId: String")
      found("final case class Event(walletId: String)") shouldBe Seq("walletId: String")
    }

    "not count a View, Request or Response, which the service answers or is asked in" in {
      found("case class WithdrawalView(walletId: String)") shouldBe empty
      found("case class PayoutRequest(walletId: String)") shouldBe empty
      found("case class PayoutResponse(walletId: String)") shouldBe empty
      found("case class PayoutPlan(walletId: String)") shouldBe Seq("walletId: String")
    }
  }

  "a process's own identity" should {
    "not count as instanceId, where the id of an entity named otherwise does" in {
      found("object O { def claim(instanceId: String): Boolean = true }") shouldBe empty
      found("object O { def claim(leaseId: String): Boolean = true }") shouldBe Seq("leaseId: String")
    }
  }

  "the rows" should {
    "count a source's string ids against limit 0, and explain each" in {
      val measurement = QualityReport.measureAll(
        Seq(
          QualityReport
            .SourceFile("m/src/main/scala/A.scala", "object A { def f(walletId: String, clientId: String) = 0 }"),
          QualityReport.SourceFile("m/src/main/scala/B.scala", "object B { def f(walletId: WalletId) = 0 }")
        ))
      TypedIds.rows(measurement.stringIds) shouldBe Seq("limit\tstring-id\t0", "string-id\tm/src/main/scala/A.scala\t2")
      TypedIds.explained(measurement.stringIds) shouldBe Seq(
        "string-id\tm/src/main/scala/A.scala\tfinding\tm/src/main/scala/A.scala:1\twalletId: String",
        "string-id\tm/src/main/scala/A.scala\tfinding\tm/src/main/scala/A.scala:1\tclientId: String"
      )
    }
  }

  "a bare type" should {
    "be a String, Int or Long qualified or not, or one inside a collection, and nothing else" in {
      def bare(tpe: String): Boolean = {
        val tree = MethodMeasures.parse("O.scala", s"object O { def f(x: $tpe): Unit = () }").fold(fail(_), identity)
        TypedIds.isBare(tree.collect { case p: scala.meta.Term.Param => p.decltpe.get }.head)
      }
      bare("String") shouldBe true
      bare("scala.Long") shouldBe true
      bare("Seq[Int]") shouldBe true
      bare("Option[scala.Long]") shouldBe true
      bare("String*") shouldBe true
      bare("Map[String, String]") shouldBe false
      bare("Custom[String]") shouldBe false
      bare("WalletId") shouldBe false
      bare("(String, Int)") shouldBe false
      bare("Seq[Seq[String]]") shouldBe true
    }
  }
}
