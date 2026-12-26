package ratchets.quality

import org.scalatest.matchers.should.Matchers
import org.scalatest.wordspec.AnyWordSpec

/** One must-match and one must-not-match group a kind, in the shapes real services write. */
class SourceRulesTest extends AnyWordSpec with Matchers {

  private val Path = "api/src/main/scala/org/example/api/Service.scala"

  private def kind(name: String, body: String): Seq[String] = {
    val tree = MethodMeasures.parse(Path, s"object O {\n$body\n}").fold(fail(_), identity)
    SourceRules.of(Map(Path -> tree))(name).getOrElse(Path, Nil).map(_.what)
  }

  "catch-all" should {
    "count an arm catching every error in a catch or a recover" in {
      kind("catch-all", "def f() = try run() catch { case _ => 0 }") should have size 1
      kind("catch-all", "def f() = try run() catch { case e => throw e }") should have size 1
      kind("catch-all", "def f() = try run() catch { case _: Throwable => 0 }") should have size 1
      kind("catch-all", "def f() = try run() catch { case e: java.lang.Throwable => log(e) }") should have size 1
      kind("catch-all", "def f() = future.recover { case _ => 0 }") should have size 1
      kind("catch-all", "def f() = future.recover { { case _ => 0 } }") should have size 1
      kind("catch-all", "def f() = future.recoverWith { case e: Throwable => retry(e) }") should have size 1
      kind("catch-all", "def f() = future.handle { case e => 0 }") should have size 1
    }

    "leave NonFatal, a named type, a guard and an ordinary match alone" in {
      kind("catch-all", "def f() = try run() catch { case NonFatal(e) => 0 }") shouldBe empty
      kind("catch-all", "def f() = try run() catch { case _: java.io.IOException => 0 }") shouldBe empty
      kind("catch-all", "def f() = try run() catch { case e: Exception => 0 }") shouldBe empty
      kind("catch-all", "def f() = try run() catch { case e if e.getMessage == null => 0 }") shouldBe empty
      kind("catch-all", "def f(x: Int) = x match { case 1 => 1; case _ => 0 }") shouldBe empty
      kind("catch-all", "def f() = future.recover(handler)") shouldBe empty // the arms are not in view
      kind("catch-all", "def f(x: Try[Int]) = x match { case Failure(_) => 0; case e => 1 }") shouldBe empty
      kind("catch-all", "def f() = future.recover { case _: TimeoutException => 0 }") shouldBe empty
      kind("catch-all", "def f() = future.map { case _ => 0 }") shouldBe empty
    }
  }

  "impl-suffix" should {
    "count a type named Impl" in {
      kind("impl-suffix", "class UserServiceImpl extends UserService; trait StoreImpl; object ClockImpl; enum ModeImpl { case A }") should have size 4
    }

    "leave other names and members alone" in {
      kind("impl-suffix", "class Implementation; val impl = 1; def implicitly = 2; class Simple") shouldBe empty
    }
  }

  "magic-duration" should {
    "count a literal duration outside a constant" in {
      kind("magic-duration", "def f() = wait(30.seconds)") shouldBe Seq("30.seconds")
      kind("magic-duration", "def f() = Duration(5, TimeUnit.SECONDS)") should have size 1
      kind("magic-duration", "def f() = FiniteDuration(5, SECONDS)") should have size 1
      kind("magic-duration", "def f() = java.time.Duration.ofMillis(250)") should have size 1
      kind("magic-duration", "def f() = x.map(_ + 5.minutes)") shouldBe Seq("5.minutes")
      kind("magic-duration", "def timeout = 10.seconds") should have size 1
      kind("magic-duration", "val total = base + 10.seconds") should have size 1
    }

    "leave a val naming the literal, a computed duration and a non-duration alone" in {
      kind("magic-duration", "val Timeout = 30.seconds") shouldBe empty
      kind("magic-duration", "private final val Timeout: FiniteDuration = 30.seconds") shouldBe empty
      kind("magic-duration", "lazy val Poll = Duration(5, TimeUnit.SECONDS)") shouldBe empty
      kind("magic-duration", "def f(n: Int) = n.seconds") shouldBe empty
      kind("magic-duration", "def f(c: Config) = Duration(c.n, SECONDS)") shouldBe empty
      kind("magic-duration", "def f() = 30.toString") shouldBe empty
      kind("magic-duration", "// 30.seconds\nval s = \"30.seconds\"") shouldBe empty
    }
  }

  "println" should {
    "count printing and the standard streams" in {
      kind("println", "def f() = println(\"x\")") should have size 1
      kind("println", "def f() = print(1)") should have size 1
      kind("println", "def f(xs: Seq[Int]) = xs.foreach(println)") should have size 1
      kind("println", "def f() = Console.println(1)") should have size 1
      kind("println", "def f() = System.out.println(1)") shouldBe Seq("System.out")
      kind("println", "def f(e: Throwable) = e.printStackTrace(System.err)") shouldBe Seq("System.err")
    }

    "leave a logger, a method of another name and an import alone" in {
      kind("println", "def f() = logger.info(\"println(x)\")") shouldBe empty
      kind("println", "def f(w: Writer) = w.println(1)") shouldBe empty
      kind("println", "def f(s: Sink) = s.print(1)") shouldBe empty
      kind("println", "import java.lang.System.out\nobject P") shouldBe empty
      kind("println", "// println(1)\ndef f() = 1") shouldBe empty
    }
  }

  "await-unsafe" should {
    "count blocking and unsafe runs" in {
      kind("await-unsafe", "def f() = Await.result(fut, 1.second)") should have size 1
      kind("await-unsafe", "def f() = scala.concurrent.Await.ready(fut, d)") should have size 1
      kind("await-unsafe", "def f() = Unsafe.unsafe { implicit u => runtime.unsafe.run(z).getOrThrow() }") should have size 1
      kind("await-unsafe", "def f() = io.unsafeRunSync()") should have size 1
      kind("await-unsafe", "def f() = unsafeRunTimed(io)") should have size 1
    }

    "leave an unrelated await and an import alone" in {
      kind("await-unsafe", "def f() = latch.await()") shouldBe empty
      kind("await-unsafe", "def f(a: Awaiter) = a.result") shouldBe empty
      kind("await-unsafe", "def f() = safeRun(io)") shouldBe empty
      kind("await-unsafe", "import zio.Unsafe.unsafe\nobject P") shouldBe empty
    }

    "leave a declared adapter's source alone and still count one outside any adapter" in {
      val adapter = "api/src/main/scala/org/example/api/db/Store.scala"
      val service = "api/src/main/scala/org/example/api/Orders.scala"
      def tree(path: String) = MethodMeasures.parse(path, "object O { def f() = Await.result(fut, 1.second) }").fold(fail(_), identity)
      val trees = Map(adapter -> tree(adapter), service -> tree(service))
      val rules = Seq(
        "adapter\t**/api/db/*.scala\tthe synchronous database adapters over the async driver",
        "root\t**/Main.scala\tthe composition root of the service process")
      val found = SourceRules.of(trees, SourceRules.Adapters.of(rules, trees.keys))("await-unsafe")
      found.keySet shouldBe Set(service)
      SourceRules.of(trees)("await-unsafe").keySet shouldBe Set(adapter, service)
    }

    "count everything when no adapter row matches a source, and refuse adapter rows covering every source" in {
      val trees = Map(Path -> MethodMeasures.parse(Path, "object O { def f() = io.unsafeRunSync() }").fold(fail(_), identity))
      val stale = Seq("adapter\t**/gone/*.scala\ta glob that no source matches any more")
      SourceRules.of(trees, SourceRules.Adapters.of(stale, trees.keys))("await-unsafe").keySet shouldBe Set(Path)
      val everything = Seq("adapter\t**\ta glob covering every production source")
      an[IllegalStateException] should be thrownBy SourceRules.Adapters.of(everything, trees.keys)
    }
  }

  "raw-sql" should {
    "count interpolators and string statements" in {
      kind("raw-sql", "def f(id: Long) = sql\"select * from t where id = $id\"") should have size 1
      kind("raw-sql", "def f() = sql\"\"\"select 1\"\"\"") should have size 1
      kind("raw-sql", "def f() = quote(infix\"now()\".as[Long])") should have size 1
      kind("raw-sql", "def f(c: Connection) = c.prepareStatement(\"select 1\")") should have size 1
      kind("raw-sql", "def f(s: Statement) = s.executeQuery(\"select 1\")") should have size 1
    }

    "leave a prepared statement's own run, other interpolators and Quill queries alone" in {
      kind("raw-sql", "def f(p: PreparedStatement) = p.executeQuery()") shouldBe empty
      kind("raw-sql", "def f(n: String) = s\"hello $n\"") shouldBe empty
      kind("raw-sql", "def f() = run(query[User].filter(_.id == 1))") shouldBe empty
      kind("raw-sql", "val s = \"select 1 from sql\"") shouldBe empty
    }
  }

  "pool-creation" should {
    "count each place a pool or thread is made" in {
      kind("pool-creation", "val a = Executors.newFixedThreadPool(4)") should have size 1
      kind("pool-creation", "val a = java.util.concurrent.Executors.newSingleThreadScheduledExecutor()") should have size 1
      kind("pool-creation", "val a = new ThreadPoolExecutor(1, 2, 1L, SECONDS, queue)") should have size 1
      kind("pool-creation", "val a = new ScheduledThreadPoolExecutor(2)") should have size 1
      kind("pool-creation", "val a = new Thread(() => run())") should have size 1
      kind("pool-creation", "val a = new Thread { override def run() = () }") should have size 1
    }

    "leave using a pool, other classes and Executors itself alone" in {
      kind("pool-creation", "def f(e: ExecutorService) = e.submit(task)") shouldBe empty
      kind("pool-creation", "val a = new ThreadFactoryBuilder()") shouldBe empty
      kind("pool-creation", "val a = Executors.callable(task)") shouldBe empty
      kind("pool-creation", "val a = Thread.currentThread()") shouldBe empty
    }
  }

  "loop-query" should {
    "count a repository call inside a loop's lambda" in {
      kind("loop-query", "def f(ids: Seq[Id]) = ids.foreach(id => userRepo.find(id))") should have size 1
      kind("loop-query", "def f(ids: List[Id]) = ids.toList.map(id => this.orderDao.find(id))") should have size 1
      kind("loop-query", "def f(ids: List[Id]) = ZIO.foreach(ids)(id => orderRepository.find(id))") should have size 1
      kind("loop-query", "def f(ids: List[Id]) = Future.traverse(ids)(id => userRepo.find(id))") should have size 1
      kind("loop-query", "def f(ids: Set[Id]) = ids.toSeq.flatMap { id => userRepo.all(id) }") should have size 1
      kind("loop-query", "def f(users: UserStore2Repo, ids: Seq[Id]) = ids.foreach { id => users.find(id) }") should have size 1
      kind("loop-query", "class C(store: OrderRepo) { def f(ids: Seq[Id]) = ids.foreach(id => store.find(id)) }") should have size 1
    }

    "count a loop over a collection held in a val or built from a repository list call" in {
      kind("loop-query", "def f() = { val rows = userRepo.all(); rows.foreach(r => orderRepo.forUser(r)) }") should have size 1
      kind("loop-query", "def f(xs: List[Id]) = { val ids = xs.map(_.next); ids.foreach(i => orderRepo.get(i)) }") should have size 1
      kind("loop-query", "def f(xs: Vector[Id]) = xs.toVector.foreach(i => orderRepo.get(i))") should have size 1
      kind("loop-query", "def f(xs: Seq[Id]) = ZIO.foreach(xs.toList)(i => orderRepo.get(i))") should have size 1
      kind("loop-query", "def f(xs: Seq[Id]) = { val first = xs.headOption; val first = xs.toList; first.foreach(i => orderRepo.get(i)) }") should have size 1
    }

    "count a repository held in a val or var of a repository type" in {
      kind("loop-query", "def f(ids: Seq[Id]) = { val store: UserRepository = build(); ids.foreach(i => store.find(i)) }") should have size 1
      kind("loop-query", "def f(ids: Seq[Id]) = { var store: UserRepository = build(); ids.foreach(i => store.find(i)) }") should have size 1
      kind("loop-query", "def f(ids: Seq[Id]) = { val store = build(); ids.foreach(i => store.find(i)) }") shouldBe empty
    }

    "leave a loop over a typed single value alone" in {
      kind("loop-query", "def f(xs: List[A]) = Option[A](x).foreach(a => userRepo.find(a))") shouldBe empty
      kind("loop-query", "def f(xs: List[A]) = xs.headOption[A].foreach(a => userRepo.find(a))") shouldBe empty
      kind("loop-query", "def f(x: A) = Try[A](x).foreach(a => userRepo.find(a))") shouldBe empty
      kind("loop-query", "def f(x: A) = Some.apply(x).foreach(a => userRepo.find(a))") shouldBe empty
    }

    "leave a loop over an Option, Either, Try or effect alone" in {
      val shapes = Seq(
        "xs.headOption", "xs.lastOption", "xs.find(_.ok)", "xs.collectFirst { case a => a }", "byId.get(k)", "Option(x)", "Some(x)",
        "None", "x.toOption", "Right(x)", "Try(x)", "xs.headOption.map(_.id)", "xs.find(_.ok).filter(_.live)", "ZIO.succeed(x)"
      )
      shapes.foreach { shape =>
        kind("loop-query", s"def f(xs: List[A]) = $shape.foreach(a => userRepo.find(a))") shouldBe empty
      }
      kind("loop-query", "def f(xs: List[A]) = { val owner = xs.headOption; owner.foreach(a => userRepo.find(a)) }") shouldBe empty
      kind("loop-query", "def f(x: A) = ZIO.foreach(Option(x))(a => userRepo.find(a))") shouldBe empty
      kind("loop-query", "def f(x: A) = Future.traverse(Some(x))(a => userRepo.find(a))") shouldBe empty
      kind("loop-query", "def f(xs: List[A]) = xs.find(_.ok).toList.map(a => userRepo.find(a))") should have size 1
    }

    "leave a call outside a loop, a monadic chain and a non-repository alone" in {
      kind("loop-query", "def f(id: Id) = userRepo.find(id)") shouldBe empty
      kind("loop-query", "def f(id: Id) = userRepo.find(id).flatMap(u => orderRepo.forUser(u))") shouldBe empty
      kind("loop-query", "def f(o: Option[Id]) = o.map(id => userRepo.find(id))") shouldBe empty
      kind("loop-query", "def f(ids: Seq[Id]) = ids.foreach(id => logger.info(id.toString))") shouldBe empty
      kind("loop-query", "def f(ids: Seq[Id]) = userRepo.findAll(ids)") shouldBe empty
      kind("loop-query", "def f(id: Id) = for { u <- userRepo.find(id); o <- orderRepo.forUser(u) } yield o") shouldBe empty
      kind("loop-query", "def f(ids: Seq[Id]) = ids.foreach(id => repoConfig.find(id))") shouldBe empty
    }
  }

  "default-collaborator" should {
    "count a default that builds or names something reaching the world" in {
      val shapes = Seq(
        "clock: Clock = Clock.systemUTC()",
        "executor: ExecutorService = Executors.newFixedThreadPool(2)",
        "context: ExecutionContext = ExecutionContext.global",
        "client: HttpClient = new HttpClient(config)",
        "repo: UserRepo = new UserRepo()",
        "now: Instant = Instant.now()",
        "id: UUID = UUID.randomUUID()",
        "source: Source = new Source(1)",
        "scheduler: Scheduler = defaultScheduler",
        "random: Random = new Random(1)",
        "http: Client = Clients.HttpClient",
        "client: Thing = PaymentClient.default()",
        "client: Thing = PaymentClient.live()",
        "client: Thing = PaymentClient.live(config).get",
        "client: Thing = PaymentClient",
        "client: Thing = PaymentClient.live[Config](config)"
      )
      shapes.foreach(p => withClue(p)(kind("default-collaborator", s"def f($p) = 1") should have size 1))
      kind("default-collaborator", "class C(val clock: Clock = Clock.systemUTC())") should have size 1
      kind("default-collaborator", "def f(a: Int, clock: Clock = Clock.systemUTC(), b: Int = 1) = 1") should have size 1
    }

    "leave a data default, a named constant and a pure value alone" in {
      val shapes = Seq(
        "tags: List[String] = Nil",
        "note: Option[String] = None",
        "limit: Int = 100",
        "name: String = \"x\"",
        "timeout: FiniteDuration = DefaultTimeout",
        "codec: Codec = Codec.UTF8",
        "none: Seq[Int] = Seq.empty",
        "money: Money = Money(1, EUR)",
        "buffer: ArrayBuffer[Int] = new ArrayBuffer[Int]()",
        "zero: Duration = Duration.Zero",
        "retry: Boolean = false",
        "path: String = PaymentClient.DefaultPath",
        "kind: Programme = ShopClient.Programme",
        "kind: Programme = Shop.Client.Programme",
        "limit: Int = ShopService.MaxItems",
        "codec: Codec = Codec.of[Utf]()"
      )
      shapes.foreach(p => withClue(p)(kind("default-collaborator", s"def f($p) = 1") shouldBe empty))
      kind("default-collaborator", "def f(clock: Clock) = 1") shouldBe empty
      kind("default-collaborator", "def f() = Clock.systemUTC()") shouldBe empty
    }
  }

  "default-boolean" should {
    "count a Boolean parameter with a default" in {
      kind("default-boolean", "def f(retry: Boolean = false) = 1") should have size 1
      kind("default-boolean", "def f(retry: scala.Boolean = true) = 1") should have size 1
      kind("default-boolean", "case class C(a: Int, strict: java.lang.Boolean = true)") should have size 1
      kind("default-boolean", "def f(a: Boolean = false, b: Boolean = true) = 1") should have size 2
    }

    "leave a Boolean without a default and every other default alone" in {
      kind("default-boolean", "def f(retry: Boolean) = 1") shouldBe empty
      kind("default-boolean", "def f(retry: Option[Boolean] = None) = 1") shouldBe empty
      kind("default-boolean", "def f(limit: Int = 1, tags: List[String] = Nil) = 1") shouldBe empty
      kind("default-boolean", "def f(clock: Clock = Clock.systemUTC()) = 1") shouldBe empty
    }
  }

  "the rows" should {
    "write the floor, every kind's limit and a row a source" in {
      val tree = MethodMeasures.parse(Path, "object O { def f() = println(1); class AImpl }").fold(fail(_), identity)
      val found = SourceRules.of(Map(Path -> tree))
      SourceRules.rows(1, found) should contain allOf (
        "scanned\tsource-rule-sources\t1",
        "limit\tcatch-all\t0",
        "limit\tloop-query\t0",
        s"println\t$Path\t1",
        s"impl-suffix\t$Path\t1"
      )
      SourceRules.rows(1, found).count(_.startsWith("limit\t")) shouldBe SourceRules.Kinds.size
      SourceRules.explained(found) should contain(s"println\t$Path\tfinding\t$Path:1\tprintln(...)")
    }
  }
}
