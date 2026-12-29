package ratchets

import java.util.concurrent.{CountDownLatch, TimeUnit}

import org.scalatest.funsuite.AnyFunSuite

class ParallelTest extends AnyFunSuite {

  test("the results keep the elements' order, whichever ends first") {
    val lastEnded = new CountDownLatch(1)
    val results = Parallel.map(Seq(1, 2), threads = 2) { n =>
      if (n == 1) assert(lastEnded.await(30, TimeUnit.SECONDS), "the second element never ran beside the first")
      else lastEnded.countDown()
      n * 10
    }
    assert(results == Seq(10, 20))
  }

  test("a failing element fails the call with its own exception, the first in order") {
    val failure = intercept[IllegalStateException](
      Parallel.map(Seq("a", "b", "c"))(name => if (name == "a") name else throw new IllegalStateException(s"cannot read $name")))
    assert(failure.getMessage == "cannot read b")
  }

  test("no element, no result") {
    assert(Parallel.map(Seq.empty[Int])(identity).isEmpty)
  }
}
