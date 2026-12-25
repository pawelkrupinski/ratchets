package ratchets.bytecode.sharedfixture

import java.time.{Clock, Instant}
import java.util.concurrent.atomic.AtomicBoolean

// SharedChainSpec: three entry points of one class (`watch`, `open`, the reopen driver's lambda) reach one shared
// callee (`ensureWatching`) whose run reads the clock twice: a stamp for the cursor's floor and a liveness stamp the
// cursor's observer takes per event. The reads are one chain's, made below every entry point. `stampedWatch` reads the
// clock itself too, a heavier chain of its own; `Ticker.tick` is a chain with one entry point.

final class Sequence(clock: Clock) {
  def next(): Instant = clock.instant()
}

final class Liveness(clock: Clock) {
  def queued(): Instant = clock.instant()
}

trait Observer {
  def onNext(event: String): Unit
}

final class Cursor(stamps: Sequence, liveness: Liveness) {
  private val subscribed = new AtomicBoolean(false)

  def open(resumeFrom: Option[String]): Unit = {
    val floor = stamps.next()
    subscribe(
      floor,
      new Observer {
        def onNext(event: String): Unit = liveness.queued(): Unit
      })
  }

  private def subscribe(floor: Instant, observer: Observer): Unit =
    if (subscribed.compareAndSet(false, true)) observer.onNext(floor.toString)
}

final class Reopen(reopen: () => Unit) {
  def serially[A](transition: => A): A = transition
  def failed(): Unit = reopen()
}

final class Stream(cursor: Cursor, clock: Clock) {
  private val attached = new AtomicBoolean(false)

  private val changeReopen: Reopen = new Reopen(() => if (attached.get()) ensureWatching())

  def watch(): Unit = {
    attached.set(true)
    ensureWatching()
  }

  def open(): Unit = if (attached.get()) ensureWatching()

  def stampedWatch(): Instant = {
    val at = clock.instant()
    ensureWatching()
    at
  }

  private def ensureWatching(): Unit = changeReopen.serially {
    if (attached.get()) open(Some("token"))
  }

  private def open(resumeFrom: Option[String]): Unit = cursor.open(resumeFrom)
}

final class Ticker(clock: Clock) {
  def tick(): Boolean = first().isBefore(second())

  private def first(): Instant = clock.instant()
  private def second(): Instant = clock.instant()
}
