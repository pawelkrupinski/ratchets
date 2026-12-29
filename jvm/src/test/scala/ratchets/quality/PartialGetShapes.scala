package ratchets.quality

import PartialGetOrigin.*

/** The partial-get rule's fixture (PartialGetsTest): compiled with the quality tests, its TASTy read by PartialGets.
  * Every line marked `// hit` must be flagged, and no other line. The measure reads the main classes, not these.
  */
object PartialGetShapes {

  def option(o: Option[Int]): Int = o.get // hit
  def some(s: Some[Int]): Int = s.get // hit
  def declaredElsewhere: Int = maybe.get // hit
  def attemptGet: Int = attempt.get // hit
  def rightProjection: Int = either.toOption.get // hit
  def right(p: Either.RightProjection[String, Int]): Int = p.get // hit
  def left(p: Either.LeftProjection[String, Int]): String = p.get // hit
  def optionalGet: Int = optional.get // hit
  def optionalGetCalled: Int = optional.get() // hit
  /** A selection starts where its receiver does: the hit is the first line. */
  def chained(o: Option[Option[Int]]): Int =
    o // hit
      .get
      .get

  val store = new Store
  def constructor: Cache = new Cache(store.get) // eta
  def method: Option[Int] = process(store.get) // eta
  def keyed: Option[Int] = store.get(1)
  def mapGet(m: Map[Int, Int]): Option[Int] = m.get(1)
  def atomic(a: java.util.concurrent.atomic.AtomicInteger): Int = a.get
  def supplier(s: java.util.function.Supplier[Int]): Int = s.get
}
