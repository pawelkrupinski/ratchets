package demo

import scala.collection.mutable.ListBuffer
import scala.util.Try
import scala.concurrent.Future

object Demo {
  private val unusedPrivate = 1
  def partial(o: Option[Int], xs: List[Int]): Int = o.get + xs.head + Try(1).get
  def nulls(): String = null
  def vars(): Int = { var x = 1; x += 1; x }
  def ret(x: Int): Int = return x
  def thr(): Int = throw new RuntimeException("x")
  def casts(a: Any): Int = if (a.isInstanceOf[Int]) a.asInstanceOf[Int] else 0
  def strPlus(o: Object): String = "a" + o
  def defaults(x: Int = 1): Int = x
  def toStr(o: Object): String = o.toString
  def platform(s: String): String = s.toUpperCase
  def eq(a: String, b: String): Boolean = a == b
  def discard(xs: ListBuffer[Int]): Unit = xs.map(_ + 1)
  def anys(): List[Any] = List(1, "a")
  def nonUnit(xs: List[Int]): Int = { xs.map(_ + 1); 1 }
  def unusedLocal(): Int = { val y = 2; 1 }
  def unusedParam(z: Int): Int = 1
}

class Init {
  val a: Int = b + 1
  val b: Int = 2
}

// One line per check the gate's kinds name (python/tests/test_scala_warnings.py replays what the lint compile reported).
// Measured 2026-12-25 (Scala 3.10.1, WartRemover 3.6.3): `unusedParam`, `anys` (Wart.Any) and Wart.NonUnitStatements on
// `nonUnit` report nothing here (why not was not looked into); -Wnonunit-statement does report `nonUnit`. Comments go at
// the end: a line moved is a row of the capture moved.
