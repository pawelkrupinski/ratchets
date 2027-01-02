package ratchets.quality

import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.atomic.{AtomicInteger, AtomicReference}

import scala.collection.mutable

/** The object-state and mutable-signature kinds' fixture (MutableStatesTest): compiled with the quality tests, its TASTy
  * read by MutableStates. A private mutable value written only while it is built (a lookup table) is no state. A line marked `// state` must be an object-state hit, `// signature` a mutable-signature hit, and
  * no other line either.
  */
object MutableStateShapes {
  private var lastSave: Long = 0L // state
  private var lastWrite: Long = 0L // state
  private val seen = mutable.Set.empty[String] // state
  private val counter = new AtomicInteger(0) // state
  private val latest = new AtomicReference[String]("") // state
  private val byKey = new ConcurrentHashMap[String, Int]() // state
  private val order = new java.util.ArrayList[String]() // state

  val shared = new AtomicInteger(0) // state
  private val answers: com.github.benmanes.caffeine.cache.Cache[String, Int] = // state
    new com.github.benmanes.caffeine.cache.Cache[String, Int] { def get(key: String, compute: String => Int): Int = compute(key) }
  private val Table: Array[Int] = Array(1, 2, 3)
  private val Lookup = { val m = new java.util.HashMap[String, Integer](); m.put("a", 1); m }

  val Limit: Int = 10
  private val names: List[String] = List("a", "b")
  private lazy val table: Map[String, Int] = names.zipWithIndex.toMap
  final val Label = "label"

  def saved(at: Long): Long = { lastSave = at; lastWrite = at; lastSave + lastWrite }

  def bumped(key: String): Int = {
    var local = 0 // a method's own var: not the object's state
    local += counter.incrementAndGet()
    seen += key
    latest.set(key)
    byKey.put(key, local)
    order.add(key)
    local + answers.get(key, _.length) + table.size + Limit + Label.length + Table(0) + Lookup.getOrDefault(key, 0).intValue
  }

  def fill(into: mutable.ListBuffer[Int]): Unit = into += 1 // a sink: mutable-sink's alone

  def total(counts: mutable.Map[String, Int]): Int = counts.values.sum // signature

  def fresh(): mutable.Buffer[Int] = mutable.Buffer(1) // signature

  def javaList(items: java.util.List[String]): Int = items.size // signature

  def built(builder: mutable.Builder[Int, List[Int]]): List[Int] = builder.result() // signature

  def hashes(of: Seq[Int]): Array[Int] = of.toArray.distinct.sorted // signature

  def plain(items: Seq[Int], byName: Map[String, Int]): Int = items.sum + byName.size

  def main(args: Array[String]): Unit = println(args.length) // the JVM's signature

  // its default's getter is the compiler's: no second hit
  final class Holder(val buffer: mutable.ArrayBuffer[Int] = mutable.ArrayBuffer.empty) // signature

  trait Reads {
    def read(into: mutable.Set[String]): Int // signature
  }

  final class Reader extends Reads {
    override def read(into: mutable.Set[String]): Int = into.size
  }
}

/** A class's state is its instances', not the JVM's: not object-state. */
final class PerInstance {
  private var calls = 0
  def call(): Int = { calls += 1; calls }
}

/** An instance's atomic beside an object of the same file: not object-state. */
final class PerInstanceCounter(start: Int) {
  def this() = this(0)
  private val next = new AtomicInteger(start)
  def take(): Int = next.incrementAndGet()
}
