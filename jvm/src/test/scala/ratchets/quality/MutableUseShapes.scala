package ratchets.quality

import java.util.concurrent.{ConcurrentLinkedQueue, Executor}

import scala.collection.mutable
import scala.concurrent.{ExecutionContext, Future}

/** The mutable-field, escaping-mutable and captured-var kinds' fixture (MutableUsesTest): compiled with the quality tests,
  * its TASTy read by MutableUseFacts. A line marked `// field` must be a mutable-field hit, `// escaping` an
  * escaping-mutable hit, `// captured` a captured-var hit (`// captured twice` two), and no other line any.
  */
object MutableUseShapes {

  given ExecutionContext = ExecutionContext.parasitic

  // --- mutable-field: service state changed from callbacks

  /** Written by a Future's callback, in a class the callbacks never build. */
  final class Poller(source: () => Future[Int]) {
    private var last = 0 // field
    private val seen = mutable.ListBuffer.empty[Int] // field
    def poll(): Future[Unit] = source().map { value => last = value; seen += value; () }
    def latest: Int = last + seen.size
  }

  /** A thread calls `run` by its name. */
  final class Ticker extends Runnable {
    private var ticks = 0L // field
    def run(): Unit = ticks += 1
    def count: Long = ticks
  }

  /** A single writer: a task queued as a Runnable runs on the draining thread. */
  final class Writer {
    private val queue = new ConcurrentLinkedQueue[Runnable]
    def submit(task: => Unit): Unit = { queue.add(() => task); drain() }
    private def drain(): Unit = Option(queue.poll()).foreach(_.run())
  }

  final class Publisher(writer: Writer) {
    private var published = 0 // field
    def publish(): Unit = writer.submit { published = published + 1; note() }
    private def note(): Unit = ()
    def count: Int = published
  }

  /** Own methods running a function later: on an executor, and by handing it on to that one. */
  final class Later(executor: Executor) {
    def later(task: => Unit): Unit = executor.execute(() => task)
    def again(task: => Unit): Unit = later(task)
  }

  final class Retrier(runs: Later) {
    private var retryDelay = 1 // field
    def retry(): Unit = runs.again { retryDelay = retryDelay * 2 }
    def delay: Int = retryDelay
  }

  /** Not counted: written only while built; only a memo; a memo or test double by name; a stream; built by the callback. */
  final class Settled(initial: Int) {
    private var value = initial
    value += 1
    def read(): Future[Int] = Future(value)
  }

  final class Memoised(source: () => Future[String]) {
    private val known = new java.util.HashMap[String, Integer]()
    def lookup(): Future[Int] = source().map(key => known.computeIfAbsent(key, _.length).intValue)
  }

  final class AnswerCache(source: () => Future[Int]) {
    private var last = 0
    def poll(): Future[Unit] = source().map(value => last = value)
    def latest: Int = last
  }

  final class FakeClock(source: () => Future[Long]) {
    private var now = 0L
    def tick(): Future[Unit] = source().map(at => now = at)
    def read: Long = now
  }

  final class Lines(in: java.io.Reader, source: () => Future[Int]) extends java.io.Reader {
    private var pumped = 0
    def pump(): Future[Unit] = source().map(n => pumped += n)
    def count: Int = pumped
    def read(into: Array[Char], offset: Int, length: Int): Int = in.read(into, offset, length)
    def close(): Unit = in.close()
  }

  final class PerCall {
    private var done = false
    def finish(): Unit = done = true
    def finished: Boolean = done
  }

  def perCall(source: () => Future[Int]): Future[Boolean] = source().map { _ =>
    val call = new PerCall
    call.finish()
    call.finished
  }

  /** A polymorphic function value applied: its `apply` names no method. */
  type Run[F[_]] = [A] => F[A] => A
  def run[F[_], A](result: Run[F])(io: F[A]): A = result(io)

  /** A field of a type parameter's type: not known to be mutable. */
  final class Box[A](val held: A)

  // --- mutable-field: accumulators, built per call and only added to

  final class Tally {
    var count = 0 // field
    val names = mutable.ListBuffer.empty[String] // field
    var longest = 0 // field
    def add(name: String): Unit = { count += 1; names += name; longest = longest max name.length }
  }

  def tally(names: Seq[String]): (Int, Int) = {
    val tally = new Tally
    names.foreach(tally.add)
    (tally.count + tally.names.size, tally.longest)
  }

  /** Not an accumulator: most of its written fields are set, not grown. */
  final class Cursor {
    var position = 0
    var line = 0
    var steps = 0
    def move(to: Int, at: Int): Unit = { position = to; line = at; steps += 1 }
  }

  def walk(moves: Seq[(Int, Int)]): Int = {
    val cursor = new Cursor
    moves.foreach((to, at) => cursor.move(to, at))
    cursor.position + cursor.line + cursor.steps
  }

  /** An accumulator whose total is also reset: the total is no accumulator, the counts are. */
  final class Meter {
    var total = 0
    var count = 0 // field
    var largest = 0 // field
    def add(amount: Int): Unit = { total += amount; count += 1; largest = largest max amount }
    def reset(): Unit = total = 0
  }

  def metered(amounts: Seq[Int]): Int = {
    val meter = new Meter
    amounts.foreach(meter.add)
    meter.reset()
    meter.total + meter.count + meter.largest
  }

  // --- escaping-mutable

  def shared(values: Seq[Int]): Future[Int] = {
    val buffer = mutable.ArrayBuffer.from(values) // escaping
    Future(buffer.sum)
  }

  def alias(values: mutable.ArrayBuffer[Int]): Future[Int] = {
    val same = values
    Future(same.sum)
  }

  def inLine(values: Seq[Int]): Int = {
    val buffer = mutable.ArrayBuffer.from(values)
    values.foreach(buffer += _)
    buffer.sum
  }

  def handedToAWriter(writer: Writer, values: Seq[Int]): Unit = {
    val buffer = mutable.ArrayBuffer.from(values)
    writer.submit(buffer.clear())
  }

  def allowed(values: Seq[String]): Future[Int] = {
    val document = new java.util.ArrayList[String]() // escaping
    values.foreach(document.add)
    Future(document.size)
  }

  final case class Fingerprint(bytes: Array[Byte]) // escaping

  final case class Tags(names: mutable.Set[String]) // escaping

  final case class Plain(names: Set[String], count: Int)

  val byBytes: Map[Array[Byte], Int] = Map.empty // escaping

  // --- captured-var

  def counted(source: Future[Seq[Int]]): Future[Int] = {
    var total = 0 // captured
    source.map { values => values.foreach(total += _); total }
  }

  def whileBelow(values: Iterator[Int], limit: Int): Int = {
    var spent = 0 // captured
    values.takeWhile(_ => spent < limit).foreach(value => spent += value)
    spent
  }

  def throughALocal(source: Future[Int]): Future[Int] = {
    var calls = 0 // captured
    def note(): Unit = calls += 1
    source.map { value => note(); value + calls }
  }

  def inAnEffect(values: Seq[Int]): Int = {
    var seen = 0 // captured
    zio.ZIO.succeed(values).map { all => seen = all.size; seen }.unsafeRun()
  }

  def everyWay(values: Iterator[Int], source: Future[Int]): Future[Int] = {
    var both = 0 // captured twice
    val doubled = values.map { value => both += value; value * 2 }
    source.map(_ + both + doubled.sum)
  }

  def plainLoop(values: Seq[Int]): Int = {
    var sum = 0
    values.foreach(sum += _)
    sum
  }
}
