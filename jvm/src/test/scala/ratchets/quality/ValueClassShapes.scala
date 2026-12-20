package ratchets.quality

import java.util.UUID

final case class ShapeId(value: UUID) extends AnyVal
final case class ShapeFee(value: BigDecimal) extends AnyVal

/** Every lambda shape ValueClassLambdas judges, as real code that runs: `crashing` throws ClassCastException on the
  * compiler that builds core (Scala 3.10.1, measured 2026-12-10), `working` does not. ValueClassLambdasTest runs both
  * lists, and reads this file to check the checker flags exactly the lines ending `// crash`, so the checker cannot
  * drift from the compiler without a test failing (a compiler that fixes the bug fails the first list: drop the check
  * then).
  *
  * This file is the one source QualityReport does not read (QualityReport.ValueClassShapesPath): it is the crashing
  * shapes on purpose.
  */
object ValueClassShapes {

  type Show = UUID => String

  // format: off
  /** A plain constructor parameter is a parameter. */
  final class FromParameter(g: UUID => String) {
    def go(ids: List[ShapeId]): List[String] = ids.map(id => g(id.value)) // crash
  }

  /** A `val` constructor parameter is a member. */
  final class FromMember(val g: UUID => String) {
    def go(ids: List[ShapeId]): List[String] = ids.map(id => g(id.value))
  }

  /** A case class's parameter is a member. */
  final case class FromField(g: UUID => String) {
    def go(ids: List[ShapeId]): List[String] = ids.map(id => g(id.value))
  }

  /** An object's `val` is a member, however it is reached. */
  object Members {
    val show: UUID => String = _.toString
    def method(u: UUID): String = u.toString
    def viaMember(ids: List[ShapeId]): List[String] = ids.map(id => show(id.value))
    def viaMethod(ids: List[ShapeId]): List[String] = ids.map(id => method(id.value))
  }

  private def ids: List[ShapeId] = List(ShapeId(UUID.randomUUID))
  private def fees: List[ShapeFee] = List(ShapeFee(BigDecimal(1)), ShapeFee(BigDecimal(2)))

  def crashing(f: UUID => String, add: (BigDecimal, BigDecimal) => BigDecimal, show: Show): Seq[(String, () => Any)] = {
    val local: UUID => String = _.toString
    val inferred = (u: UUID) => u.toString
    Seq(
      "parameter" -> (() => ids.map(id => f(id.value))), // crash
      "parameter apply" -> (() => ids.map(id => f.apply(id.value))), // crash
      "typed lambda parameter" -> (() => ids.map((id: ShapeId) => f(id.value))), // crash
      "alias to a function type" -> (() => ids.map(id => show(id.value))), // crash
      "local val" -> (() => ids.map(id => local(id.value))), // crash
      "local val of a lambda" -> (() => ids.map(id => inferred(id.value))), // crash
      "Option.map" -> (() => ids.headOption.map(id => f(id.value))), // crash
      "foreach" -> (() => ids.foreach(id => f(id.value))), // crash
      "two parameters" -> (() => fees.lazyZip(fees).map((a, b) => add(a.value, b.value))), // crash
      "for yield" -> (() => for (id <- ids) yield f(id.value)), // crash
      "for" -> (() => for (id <- ids) f(id.value)), // crash
      "for with a guard" -> (() => for (id <- ids if id.value != null) yield f(id.value)), // crash
      "braced body" -> (() => ids.map(id => { f(id.value) })), // crash
      "braced lambda" -> (() => ids.map{id => f(id.value)}), // crash
      "for over two generators" -> (() => for (_ <- List(1); id <- ids) yield f(id.value)), // crash
      "constructor parameter" -> (() => new FromParameter(f).go(ids)) // the lambda is in FromParameter
    )
  }

  def working(f: UUID => String, add: (BigDecimal, BigDecimal) => BigDecimal): Seq[(String, () => Any)] = {
    val make: ShapeId => String = id => id.value.toString
    val fromId: UUID => ShapeId = ShapeId(_)
    Seq(
      "object member val" -> (() => Members.viaMember(ids)),
      "object method" -> (() => Members.viaMethod(ids)),
      "val constructor parameter" -> (() => new FromMember(f).go(ids)),
      "case class field" -> (() => FromField(f).go(ids)),
      "pattern" -> (() => ids.map { case ShapeId(v) => f(v) }),
      "val first in a block" -> (() => ids.map { id => val v = id.value; f(v) }),
      "call then more" -> (() => ids.map(id => f(id.value).length)),
      "wrapped" -> (() => ids.map(id => Some(f(id.value)))),
      "wrapping instead" -> (() => ids.map(id => make(ShapeId(id.value)))),
      "wrapped argument" -> (() => ids.map(_.value).map(u => make(fromId(u)))),
      "an extra argument" -> (() => ids.map(id => add(BigDecimal(1), BigDecimal(id.value.hashCode)))),
      "unwrapped first" -> (() => ids.map(_.value).map(f)),
      "not every argument unwrapped" -> (() => fees.lazyZip(fees).map((a, b) => add(a.value, b.value + 1)))
    )
  }
  // format: on
}
