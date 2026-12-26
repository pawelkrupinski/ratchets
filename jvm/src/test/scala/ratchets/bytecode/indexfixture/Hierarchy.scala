package ratchets.bytecode.indexfixture

import java.util.concurrent.Callable

// EffectIndexSpec: a method declared at the top of a trait chain two types deep (the class below it gets a forwarder), overridden further down, plus a task and a private method.
trait Top {
  def m(): Int = 1
}
trait Mid extends Top
class Leaf extends Mid {
  private def hidden: Int = 2
  def viaHidden: Int = hidden
}
class Sub extends Leaf {
  override def m(): Int = 3
}
class Unrelated {
  def other(): Int = 4
}
class Job extends Callable[Int] {
  def call(): Int = 5
}
