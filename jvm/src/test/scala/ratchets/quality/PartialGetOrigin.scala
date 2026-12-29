package ratchets.quality

/** The partial-get rule's fixture (PartialGetsTest): values declared in a file of their own, so a `.get` on them in
  * PartialGetShapes is one a source reader cannot type.
  */
object PartialGetOrigin {
  val maybe: Option[Int] = Some(1)
  val attempt: scala.util.Try[Int] = scala.util.Success(1)
  val either: Either[String, Int] = Right(1)
  val optional: java.util.Optional[Int] = java.util.Optional.of(1)

  /** A lookup with a key: `get` is passed on, never read. */
  final class Store {
    def get(key: Int): Option[Int] = Some(key)
  }

  final class Cache(val lookup: Int => Option[Int])

  def process(lookup: Int => Option[Int]): Option[Int] = lookup(1)
}
