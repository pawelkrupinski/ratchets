package ratchets.bytecode.falsepositivefixture

import java.nio.file.{Files, Path}
import java.time.{Clock, Instant}

/* THE FALSE-POSITIVE PAIRS of the `mixed` and `clock-reads` measures (FalsePositivesSpec): each a shape a measure once
 * counted that is not what it measures (`// must not count: <kind>`) beside its twin that is (`// must count: <kind>`).
 * Ported from a consumer's fixes of 2026-12-20: the library's own copy of its fixture pairs. */

/** A method applying one thunk its constructor was handed evaluates that thunk only, the one its field holds (`every`, a
  * `=> Duration`), never the `() => Instant` handed beside it, which it keeps for another method.
  */
final class Kept(read: () => Instant, every: => java.time.Duration) {
  def armed(clock: Clock): Instant = { // must not count: clock-reads
    every.getSeconds
    clock.instant()
  }
  def ran(clock: Clock): Instant = { // must count: clock-reads
    read()
    clock.instant()
  }
}
object Keeping {
  def kept(clock: Clock): Kept = new Kept(() => clock.instant(), java.time.Duration.ofSeconds(1))
}

/** A port whose watch calls its callbacks once per change, on a thread of its own (the spec's rules name `watch` a task
  * armer), and an implementation of it: a call on the implementation is the port's member's.
  */
trait ChangeFeed {
  def watch(onChange: (String, Long) => Unit, onDelete: String => Unit): Unit
}
final class MemoryFeed extends ChangeFeed {
  def watch(onChange: (String, Long) => Unit, onDelete: String => Unit): Unit = ()
}

/** A callback handed to a task armer runs per change: a unit of its own, as a task is (its body behind the
  * `$anonfun$adapted$` bridge too); a function handed to a method that runs it at once is the caller's.
  */
object Watching {
  def watched(feed: MemoryFeed, clock: Clock): Instant = { // must not count: clock-reads
    feed.watch((_, _) => { clock.instant(); () }, _ => ()) // a (String, Long) callback: built as a boxing bridge
    clock.instant()
  }
  def each(rows: Seq[Int])(visit: Int => Unit): Unit = rows.foreach(visit)
  def visited(rows: Seq[Int], clock: Clock): Instant = { // must count: clock-reads
    each(rows)(_ => { clock.instant(); () })
    clock.instant()
  }
}

/** A clock read marked `// reread: <why>` is a deliberate second read, as a marked repeat read is; the same read unmarked
  * still counts.
  */
object Rereading {
  def marked(clock: Clock): Long = { // must not count: clock-reads
    val started = clock.millis()
    clock.millis() - started // reread: the run took time; its end is read after it
  }
  def unmarked(clock: Clock): Long = { // must count: clock-reads
    val started = clock.millis()
    clock.millis() - started
  }
}

/** A match on a constructor val typed by the source's own data enum dispatches on a decision its builder made, as a match
  * on a parameter of our types does; on a field of a library enum it decides.
  */
enum FixturePace {
  case Fast, Slow, Paused
}
final class Paced(pace: FixturePace, unit: java.util.concurrent.TimeUnit, root: Path) {
  def started(): Boolean = pace match { // must not count: mixed
    case FixturePace.Fast   => Files.exists(root)
    case FixturePace.Slow   => Files.isDirectory(root)
    case FixturePace.Paused => Files.isReadable(root)
  }
  def timed(): Boolean = {
    given CanEqual[java.util.concurrent.TimeUnit, java.util.concurrent.TimeUnit] = CanEqual.derived
    unit match { // must count: mixed
      case java.util.concurrent.TimeUnit.SECONDS => Files.exists(root)
      case java.util.concurrent.TimeUnit.MINUTES => Files.isDirectory(root)
      case _                                     => Files.isReadable(root)
    }
  }
}

/** A constructor's lines span the members it initialises after a method, but a lambda that method builds (`Try`'s
  * by-name, a bare `$anonfun$1`) is the method's code, never the constructor's: building the class reaches no IO. One the
  * constructor builds itself is its own.
  */
final class ReadLater(root: Path) {
  def size(): Long = {
    val tried = scala.util.Try(Files.size(root))
    tried.fold(_ => 0L, identity)
  }
  val label: String = root.toString
}
final class ReadNow(root: Path) {
  val size: Long = {
    val tried = scala.util.Try(Files.size(root))
    tried.fold(_ => 0L, identity)
  }
}
object Built {
  def later(kind: Int, root: Path): AnyRef = kind match { // must not count: mixed
    case 0 => new ReadLater(root)
    case 1 => new ReadLater(root.getParent)
    case _ => root
  }
  def now(kind: Int, root: Path): AnyRef = kind match { // must count: mixed
    case 0 => new ReadNow(root)
    case 1 => new ReadNow(root.getParent)
    case _ => root
  }
}

/** A call through a port the caller was handed runs the implementation it was handed: when the port has two production
  * implementations (here a type parameter bounded by it), one implementation's clock read is none of the caller's chain;
  * when it has one, its read is -- as is a trait's own method that every class mixing it in runs.
  */
trait FixtureCodec {
  def encode(value: String): String
}
final class PlainCodec extends FixtureCodec {
  def encode(value: String): String = value.trim
}
final class StampingCodec(clock: Clock) extends FixtureCodec {
  def encode(value: String): String = s"$value@${clock.instant()}"
}
final class GenericStore[C <: FixtureCodec](codec: C, root: Path) {
  def put(value: String): Unit = { Files.writeString(root, codec.encode(value)); () }
}
trait FixtureTicker {
  def stamp(label: String): String
}
final class ClockTicker(clock: Clock) extends FixtureTicker {
  def stamp(label: String): String = s"$label@${clock.instant()}"
}
trait FixtureStamps {
  def clock: Clock
  def stampedAt(label: String): String = s"$label@${clock.instant()}"
}
final class LeftStamps(val clock: Clock) extends FixtureStamps
final class RightStamps(val clock: Clock) extends FixtureStamps
object Dispatching {
  def stored(store: GenericStore[PlainCodec], clock: Clock): Unit = { // must not count: clock-reads
    store.put(clock.instant().toString)
  }
  def stamped(ticker: FixtureTicker, clock: Clock): String = { // must count: clock-reads
    ticker.stamp(clock.instant().toString)
  }
  def mixedIn(stamps: FixtureStamps, clock: Clock): String = { // must count: clock-reads
    stamps.stampedAt(clock.instant().toString)
  }
}

/** Two overloads are two methods: a call of one reaches its reads alone, never its namesake's. */
final class Rounder(clock: Clock) {
  def round(): Long = clock.millis() / 1000
  def round(step: Long): Long = clock.millis() / step
}
object Rounding {
  def once(rounder: Rounder): Long = rounder.round(60L) // must not count: clock-reads
  def both(rounder: Rounder): Long = rounder.round() + rounder.round(60L) // must count: clock-reads
}
