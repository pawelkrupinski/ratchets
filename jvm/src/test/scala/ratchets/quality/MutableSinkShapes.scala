package ratchets.quality

import java.util.concurrent.{ConcurrentHashMap, LinkedBlockingQueue}

import scala.collection.mutable

/** Callbacks with a type of their own, declared away from the shapes as a repository declares them. */
object SinkTypes {
  opaque type Ledger = Throwable => Unit
  object Ledger {
    def apply(record: Throwable => Unit): Ledger = record
    extension (ledger: Ledger) def record(failure: Throwable): Unit = ledger(failure)
  }
  type Reading = String => Unit
  opaque type Told[A] = A => Unit
  object Told {
    extension [A](told: Told[A]) def tell(value: A): Unit = told(value)
  }
  type Compile = (Seq[String], Int) => Unit
}

/** The mutable-sink rule's fixture (MutableSinksTest): compiled with the quality tests, its TASTy read by MutableSinks. The line
  * of every parameter marked `// hit` must be flagged, and no other line. The measure reads the main classes, not these.
  */
object MutableSinkShapes {
  import SinkTypes.*

  def failureCallback(n: Int, onFailure: Throwable => Unit): Int = // hit
    try n / 0
    catch { case e: ArithmeticException => onFailure(e); 0 }

  def failureOfAnItem(onException: (String, Exception) => Unit): Unit = // hit
    onException("row", new Exception("broken"))

  def namedCallback(read: Reading, key: String): Int = { // hit
    read(key)
    key.length
  }

  def namedOpaque(failures: List[Exception])(using ledger: Ledger): Unit = // hit
    failures.foreach(ledger.record)

  def namedGeneric(told: Told[Int], n: Int): Unit = told.tell(n) // hit

  def addsToBuffer(items: List[Int], out: mutable.ListBuffer[Int]): Int = { // hit
    items.foreach(i => if (i > 1) out += i)
    items.size
  }

  def addsAll(items: List[Int], out: mutable.Set[Int]): Unit = // hit
    out ++= items

  def addsToJava(items: List[String], out: java.util.Set[String]): Unit = // hit
    items.foreach(out.add)

  def addsToJavaAsAStatement(items: List[String], out: java.util.List[String]): Int = { // hit
    out.add("first")
    items.size
  }

  def addsAndHandsOn(items: List[Int], out: mutable.Set[Int]): Unit = { // hit
    out += 1
    addsAll(items, out)
  }

  def toABuilder(out: mutable.Builder[Int, List[Int]]): Unit = // hit
    out += 1

  def addsInAChain(out: mutable.ListBuffer[Int]): Unit = // hit
    out += 1 += 2

  def handsOnByName(items: List[Int], show: Int => Unit, out: mutable.Set[Int]): Unit = { // hit
    items.foreach(show)
    out += 1
    addsAll(items, out = out)
  }

  def nested(items: List[Int]): Set[Int] = {
    val seen = mutable.Set.empty[Int]
    def note(into: mutable.Set[Int]): Unit = into ++= items // hit
    note(seen)
    seen.toSet
  }

  // a map only filled (a memo the caller keeps), an array changed in place: set, sorted, copied into
  def memo(held: mutable.Map[String, Int]): Unit = held("a") = 1 // hit
  def memoOfTiers(key: String, byKey: mutable.Map[String, Seq[String]]): Seq[String] = // hit
    byKey.getOrElseUpdate(key, Seq(key)).map("tier:" + _)
  def javaFill(into: java.util.Map[String, Int], names: List[String]): Unit = // hit
    names.foreach(name => into.put(name, name.length))
  def fills(row: Array[Int]): Unit = row(0) = 1 // hit
  def sortsAndReads(hashes: Array[Int], count: Int): Array[Int] = { // hit
    java.util.Arrays.sort(hashes, 0, count)
    java.util.Arrays.copyOf(hashes, if (count > 0 && hashes(0) == 0) 1 else count)
  }
  def copiesInto(from: Array[Int], to: Array[Int]): Unit = System.arraycopy(from, 0, to, 0, from.length) // hit

  // an effect or a consumer: the callback says what to do, it is not told what was found
  def pause(sleep: Long => Unit): Unit = sleep(1L)
  def pages(items: List[Int], onPage: List[Int] => Unit): Unit = items.grouped(2).foreach(onPage(_))
  def cleanUp(close: () => Unit): Unit = close()
  def loan[A](body: => A): A = body
  def answers(describe: Throwable => String): String = describe(new Exception("broken"))
  def namedAction(compile: Compile): Unit = compile(Nil, 1)

  // handed on or kept, not called here
  def handsOn(onFailure: Throwable => Unit): Int = failureCallback(1, onFailure)
  final class Keeps(onFailure: Throwable => Unit, out: mutable.Set[Int]) {
    def fail(e: Throwable): Unit = { out += 1; onFailure(e) }
  }
  def keeps(onFailure: Throwable => Unit): Keeps = new Keeps(onFailure, mutable.Set.empty)

  // a collection the method reads too: its working state, not where it reports
  def dedupes(items: List[Int], seen: mutable.Set[Int]): List[Int] = items.filter { i =>
    val fresh = !seen.contains(i)
    seen += i
    fresh
  }
  def dedupesByAdd(items: List[String], seen: java.util.Set[String]): List[String] = items.filter(seen.add)
  def dedupesInACondition(item: String, seen: mutable.Set[String]): Int = if (seen.add(item)) 1 else 0
  def stores(out: mutable.Set[Int]): Option[mutable.Set[Int]] = { out += 1; Some(out) }
  def returns(out: mutable.ListBuffer[Int]): mutable.ListBuffer[Int] = { out += 1; out }
  def drains(queue: mutable.Queue[Int]): Int = queue.dequeue()

  // a concurrent map, a text builder or writer a render helper writes, a map also read, an array only read, a queue
  // between threads, an atomic
  def javaMemo(held: ConcurrentHashMap[String, Int]): Unit = { val _ = held.put("a", 1) }
  def writes(out: StringBuilder): Unit = { val _ = out.append("a") }
  def writesJava(out: java.lang.StringBuilder): Unit = { val _ = out.append("a") }
  def renders(out: StringBuilder, name: String): StringBuilder = out ++= "<b>" ++= name ++= "</b>"
  def readsToo(held: mutable.Map[String, Int]): Int = { held("a") = 1; held.getOrElse("b", 0) }
  def reads(row: Array[Int]): Int = row(0) + row.length
  def crosses(queue: LinkedBlockingQueue[Int]): Unit = queue.put(1)
  def crossesByAdd(queue: LinkedBlockingQueue[Int]): Unit = { queue.add(1); () }

  // a method on the collection itself, and a signature an interface gave
  extension (numbers: mutable.Set[Int]) def addTwice(n: Int): Unit = { numbers += n; numbers += n + 1 }
  trait Scanner {
    def scan(onFailure: Throwable => Unit, out: mutable.Set[Int]): Unit
  }
  object FileScanner extends Scanner {
    def scan(onFailure: Throwable => Unit, out: mutable.Set[Int]): Unit = { out += 1; onFailure(new Exception("broken")) }
  }

  def local(items: List[Int]): Int = {
    val out = mutable.ListBuffer.empty[Int]
    out ++= items
    out.size
  }
}
