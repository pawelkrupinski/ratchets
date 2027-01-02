package zio

/** A stand-in for the effect library's type, by its name alone: the library does not depend on it, and MutableUsesTest's
  * fixture needs a closure an effect runs.
  */
final class ZIO[+A](run: () => A) {
  def map[B](next: A => B): ZIO[B] = new ZIO(() => next(run()))
  def unsafeRun(): A = run()
}

object ZIO {
  def succeed[A](value: => A): ZIO[A] = new ZIO(() => value)
}
