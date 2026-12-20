package ratchets.bytecode.falsepositivefixture

import java.nio.file.{Files, Path}
import java.time.{Clock, Instant}

/* THE FALSE-POSITIVE PAIRS of the `mixed` and `clock-reads` measures (FalsePositivesSpec): each a shape a measure once
 * counted that is not what it measures (`// must not count: <kind>`) beside its twin that is (`// must count: <kind>`).
 * Ported with movies' fixes of 2026-12-20 (its commit 312e6d19d93), the library's own copy of its fixture pairs. */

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
  def timed(): Boolean = unit match { // must count: mixed
    case java.util.concurrent.TimeUnit.SECONDS => Files.exists(root)
    case java.util.concurrent.TimeUnit.MINUTES => Files.isDirectory(root)
    case _                                     => Files.isReadable(root)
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
