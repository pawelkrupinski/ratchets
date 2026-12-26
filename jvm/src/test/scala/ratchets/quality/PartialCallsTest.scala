package ratchets.quality

import ratchets.TestRules
import org.scalatest.matchers.should.Matchers
import org.scalatest.wordspec.AnyWordSpec

/** The partial-call measure: each shape that counts has its twin that does not (the owner, 2026-12-10: Tapir and sttp
  * `get`, eta-referenced lookups, a Java API's `null`). `declared` stands for the names the rest of the repository
  * declares.
  */
class PartialCallsTest extends AnyWordSpec with Matchers {

  private def calls(body: String, declared: Set[String] = Set.empty, header: String = ""): Seq[String] =
    MethodMeasures
      .parse("Example.scala", s"$header\nobject Example {\n$body\n}")
      .fold(fail(_), tree => PartialCalls.of(tree, declared ++ PartialCalls.declaredNames(Seq(tree)), TestRules.Everything).map(_.what))

  "an Option's get" should {
    "count; the same selection on a Tapir endpoint or an sttp request does not" in {
      calls("def f(o: Option[Int]) = o.get") shouldBe Seq(".get")
      calls("val base = adminEndpoint.in(\"x\")\nval list = base.get") shouldBe empty
      calls("val list = adminEndpoint.get.in(\"x\")") shouldBe empty
      calls("val list = sttp.tapir.endpoint.get") shouldBe empty
      calls("def f = basicRequest.get") shouldBe empty
      calls("def f(base: Option[Int]) = base.get") shouldBe Seq(".get")
      calls("def f(config: Config) = config.endpoint.get") shouldBe Seq(".get")
    }

    "count; the same name handed on as a lookup function does not" in {
      calls("def f(o: Option[Int], ids: Seq[Int]) = ids.traverse(o.get)") shouldBe empty
      calls("def f(repo: Repo, ids: Seq[Int]) = ids.flatTraverse(repo.get)") shouldBe empty
      calls("def f(repo: Repo, id: Int) = process(repo.get)") shouldBe Seq(".get")
      calls("def f(lookup: String => Option[String] = sys.env.get) = 1") shouldBe empty
      calls("def f(lookup: Option[String] = sys.env.get) = 1") shouldBe Seq(".get")
    }

    "count; a total holder's, a quicklens path's and a call with arguments do not" in {
      calls("private val state = new java.util.concurrent.atomic.AtomicReference(0)\ndef f = state.get") shouldBe empty
      calls("final case class Watched(phase: AtomicReference[Int])\ndef f(w: Watched) = w.phase.get") shouldBe empty
      calls("final case class Watched(phase: Option[Int])\ndef f(w: Watched) = w.phase.get") shouldBe Seq(".get")
      calls("def f(pool: ExecutorService) = pool.submit(task).get") shouldBe empty
      calls("def f(m: Map[Int, Int]) = (m.get(1), javaThing.get())") shouldBe empty
      calls("def f(doc: Document) = doc.get[BsonString](\"host\")") shouldBe empty
      calls("def f(api: Api) = api.modify(_.paths.each.get.each.responses)") shouldBe empty
      calls("def f(api: Api) = api.modify(_.paths.each.head.each.responses)") shouldBe empty
      calls("def f(api: Api) = api.paths.head.each") shouldBe Seq(".head")
      calls("def f(xs: Seq[Api]) = xs.map(_.each.name).head") shouldBe Seq(".head")
    }
  }

  "the other partial calls" should {
    "count" in {
      calls(
        "def f(xs: Seq[Int], a: Any) = (xs.head, xs.last, xs.tail, xs.reduce(_ + _), a.asInstanceOf[Int], a.isInstanceOf[Int])"
      ) shouldBe Seq(".head", ".last", ".tail", ".reduce", ".asInstanceOf", ".isInstanceOf")
      calls("def f(xs: Seq[Int]) = xs.headOption") shouldBe empty
    }
  }

  "null" should {
    "count as a default, a stored value, a return of ours or an argument of a callee we declare" in {
      calls("final case class Uri(amount: BigDecimal = null)") shouldBe Seq("null")
      calls("var cached: String = null") shouldBe Seq("null")
      calls("def f(x: Int): String = if (x > 0) \"a\" else null") shouldBe Seq("null")
      calls("def make(a: String, b: String) = a\ndef f = make(\"a\", null)") shouldBe Seq("null")
      calls("def f = new Mine(null)\nclass Mine(a: String)") shouldBe Seq("null")
    }

    "not count as an argument of a Java API's call, constructor or extends" in {
      calls("def f = new java.util.concurrent.atomic.AtomicReference(null)") shouldBe empty
      calls("def f(service: Service) = service.getWallet(null: String)") shouldBe empty
      calls("def f(service: Service) = service.getStatus(null, null)") shouldBe empty
      calls("def f = Transaction.createEthCallTransaction(null, to, data)") shouldBe empty
      calls("final class Stopped(r: String) extends RuntimeException(r, null, false, false)") shouldBe empty
      calls(
        "def f = new Transaction(a, null)",
        header = "import org.web3j.protocol.core.methods.request.Transaction") shouldBe empty
      calls("def f = new Transaction(a, null)\nclass Transaction(a: String, b: String)") shouldBe Seq("null")
    }

    "count a callee we declare even when named by a call on a value of ours, and not one on a Java value" in {
      calls("def f = Settings(baseDatadir = null)\ndef Settings(baseDatadir: String) = 1") shouldBe Seq("null")
      calls("class Wallets { def remove(a: String) = 1 }\ndef f(w: Wallets) = w.remove(null)") shouldBe Seq("null")
      calls(
        "class Wallets { def remove(a: String) = 1 }\ndef f(w: java.util.Map[String, String]) = w.remove(null)") shouldBe empty
    }

    "not count when compared with what a Java API returned, but count against a member of ours" in {
      calls("def f(e: Throwable) = e.getMessage != null") shouldBe empty
      calls("def f(e: Throwable) = e == null") shouldBe empty
      calls("def f(m: java.util.Map[String, String]) = m.remove(\"k\") == null") shouldBe empty
      calls("def f(slot: Slot) = null != slot") shouldBe empty
      calls(
        "def remove(a: String) = 1\nval addresses = new ConcurrentHashMap[String, String]()\ndef f = addresses.remove(\"a\") == null") shouldBe empty
      calls(
        "def remove(a: String) = 1\nval addresses = Map(\"a\" -> \"b\")\ndef f = addresses.remove(\"a\") == null") shouldBe Seq(
        "null")
      calls("def f(e: Throwable) = e.getCause match { case t: RuntimeException => t != null }") shouldBe empty
      calls("def f(e: Option[String]) = e == null") shouldBe Seq("null")
      calls("def f(slot: Slot) = null != slot\nclass Slot") shouldBe Seq("null")
      calls("def f(user: User) = user.name == null\nfinal case class User(name: String)") shouldBe Seq("null")
      calls(
        "def f(user: User) = user.find(1) != null\nfinal case class User(id: Int) { def find(i: Int) = this }") shouldBe Seq(
        "null")
    }

    "not count when an override of an external interface returns it, and count one of ours" in {
      calls("def provider = new RSAKeyProvider {\n  override def getPrivateKeyId: String = null\n}") shouldBe empty
      calls("trait Mine { def a: String }\ndef mine = new Mine {\n  override def a: String = null\n}") shouldBe Seq(
        "null")
      calls("def provider = new RSAKeyProvider {\n  def getPrivateKeyId: String = null\n}") shouldBe Seq("null")
    }
  }

  "the lookups and totals the profiles know" should {
    "not count a get handed to a profile's higher-order call, as a call or an infix" in {
      calls("def f(repo: Repo, ids: Seq[Int]) = ids.mapZIO(repo.get)") shouldBe empty
      calls("def f(repo: Repo, ids: Seq[Int]) = ids flatMap repo.get") shouldBe empty
      calls("def f(repo: Repo, ids: Seq[Int]) = ids mapZIO repo.get") shouldBe empty
      calls("def f(repo: Repo, ids: Seq[Int]) = ids foo repo.get") shouldBe Seq(".get")
    }

    "count a get of a call's answer or a type application that is not applied, not a var of a total holder's" in {
      calls("def f = lookup(1).get") shouldBe Seq(".get")
      calls("def f(doc: Document) = doc.get[BsonString]") shouldBe Seq(".get")
      calls("var phase = new AtomicInteger(0)\ndef f = phase.get") shouldBe empty
      calls("var phase: AtomicInteger = make()\ndef f = phase.get") shouldBe empty
      calls("var phase = make()\ndef f = phase.get") shouldBe Seq(".get")
    }

    "not count the get of a parameter typed as an endpoint" in {
      calls("def f(base: PublicEndpoint[Unit, Unit, Unit, Any]) = base.get") shouldBe empty
    }
  }

  "a null handed to a callee or compared" should {
    "not count when the callee's value is bound by a lambda, class, case, block or var of a Java type" in {
      // `remove` is declared: only the value it is called on can say the callee is a Java API's
      val ours = "def remove(a: String) = 1\n"
      calls(ours + "def f(xs: Seq[Int]) = xs.map((w: java.util.Map[String, String]) => w.remove(null))") shouldBe empty
      calls(ours + "class Holder(m: java.util.Map[String, String]) { def f = m.remove(null) }") shouldBe empty
      calls(ours + "def f(o: Any) = o match { case y => y.remove(null) }") shouldBe empty
      calls(ours + "def f = { val m = new java.util.HashMap[String, String](); m.remove(null) }") shouldBe empty
      calls(ours + "def f = { var m = new java.util.HashMap[String, String](); m.remove(null) }") shouldBe empty
      calls(ours + "def f = { val m: java.util.Map[String, String] = make(); m.remove(null) }") shouldBe empty
    }

    "count when the bound value is of ours, a Scala collection or its callee is declared" in {
      val ours = "def remove(a: String) = 1\n"
      calls(ours + "def f = { val m: Map[String, String] = make(); m.remove(null) }") shouldBe Seq("null")
      calls(ours + "def f = { var m = Map(\"a\" -> \"b\"); m.remove(null) }") shouldBe Seq("null")
      calls(ours + "def f(m: Map[String, String]) = (m + (\"a\" -> \"b\")).remove(null)") shouldBe Seq("null")
    }

    "read through a type application and an ascription to the callee's value" in {
      calls("def f(service: Service) = service.call[Int](null)") shouldBe empty
      calls("def call(a: String) = 1\ndef f(service: Service) = (service: Svc).call(null)") shouldBe empty
      calls("def call(a: String) = 1\ndef f(x: Int) = (x + 1).call(null)") shouldBe Seq("null")
    }
  }

  "the declared names" should {
    "be members and constructor fields, not locals" in {
      val source =
        "class A(val field: Int) { def member = { val local = 1; def inner = 2; local } }\nobject B { val thing = 1 }"
      val tree = MethodMeasures.parse("A.scala", source).fold(fail(_), identity)
      PartialCalls.declaredNames(Seq(tree)) shouldBe Set("A", "field", "member", "B", "thing")
    }
  }
}
