package ratchets.bytecode.indexfixture

// EffectIndexSpec: a name two classes up (nothing between declares it), an overload next to a generic bridge, lazy vals handing a lambda to a production class, and the bare lambdas of local vals (built by a method, a bridge or another lambda).
class Base {
  def n(): Int = 1
}
class Between extends Base
class Low extends Between

trait Sink[T] {
  def put(t: T): Int
}
class Strings extends Sink[String] {
  def put(t: String): Int = 1
  def put(i: Int): Int = 2
}

final class Holder(val thunk: () => Int)
trait LazyHolder {
  lazy val held: Holder = new Holder(() => 7)
}
class LazyImpl extends LazyHolder
class LazyOwn {
  lazy val held: Holder = new Holder(() => List(1).map(x => x + 1).sum)
  lazy val kept: Int = keep(() => List(1).map(x => x + 1).sum)
  def keep(thunk: () => Int): Int = thunk()
}

object Shapes {
  def local(xs: Seq[Int]): Int = {
    val ys = xs.map(x => x + 1)
    val zs: Seq[Seq[Int]] = ys.map(y => Seq(y).map(z => z + 1))
    val ws = ys.flatMap { y => Seq(y).map(z => Seq(z).map(w => w + 1).sum) }
    zs.size + ws.size
  }
  // one line: the method's lines hold the bare lambda a lifted lambda builds
  def nestedLocal(xs: Seq[Int]): Seq[Int] = xs.map { x => val ys = Seq(x).map(y => Seq(y).map(z => z + 1).sum); ys.size }
}
