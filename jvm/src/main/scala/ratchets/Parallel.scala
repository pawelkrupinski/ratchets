package ratchets

import java.util.concurrent.{ExecutionException, Executors}

import scala.util.control.Exception.catching

/** Independent work over many elements, on a pool of its own that ends with the call. */
private[ratchets] object Parallel {

  /** `f` over every element, `threads` at a time (one a core by default), the results in the elements' order. An `f` that
    * throws fails the whole call with its own exception, the first in that order.
    */
  def map[A, B](elements: Seq[A], threads: Int = Runtime.getRuntime.availableProcessors)(f: A => B): Seq[B] = {
    val pool = Executors.newFixedThreadPool(threads)
    try elements.map(a => pool.submit(() => f(a))).map(started => resultOf(started.get()))
    finally { val _ = pool.shutdownNow() }
  }

  /** A pooled task's result, its own exception thrown in place of the pool's wrapper. */
  def resultOf[A](get: => A): A =
    catching(classOf[ExecutionException]).withApply(wrapped => throw Option(wrapped.getCause).getOrElse(wrapped))(get)
}
