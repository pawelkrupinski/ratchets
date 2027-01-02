package ratchets.quality

import ListAppends.Hit
import MutableUses.{Facts, Later, Local}

/** Two opt-in kinds over the [[MutableUses]] facts, production sources only (test-kit modules left out):
  *
  * `escaping-mutable` (`opt-in<TAB>escaping-mutable`): a mutable value (a mutable collection, a java.util collection or
  * map, an array, a builder) that leaves the code that made it where another piece of code may change it, or see it
  * change:
  *   - captured by code that runs later: a value a method makes, used inside a closure run on another thread or after
  *     the method returns ([[Callbacks]]);
  *   - a map's key or a set's element: its hash moves when it changes (a tripwire: no such code is expected);
  *   - a case class's field: equality, hashing and `copy` share it.
  *     A type a `mutable-allowed` row names (a driver's document) is not counted, nor a parameter the `mutable-sink` or
  *     `mutable-signature` kind already counts.
  *
  * Both read a `Runnable` as run later only when it is handed to no call: one handed to a single writer's queue runs
  * while its caller waits for it, so what it captures is not shared.
  *
  * `captured-var` (`opt-in<TAB>captured-var`): a method's local `var` read or written inside a closure that runs later:
  * on another thread, in a lazy collection's later step, or inside an effect, directly or through a local method such a
  * closure calls. A fold, a scan or a value handed on says it without a var.
  */
private[quality] object MutableEscapes {

  val EscapingKind: String = "escaping-mutable"
  val CapturedKind: String = "captured-var"

  /** The escaping-mutable hits over the `production` sources, `allowed` naming the types not counted. */
  def escaping(facts: Facts, production: Set[String], allowed: Set[String]): Vector[Hit] = {
    val callbacks = new Callbacks(facts.graph, MutableUses.Runnables.Unhanded)
    val byLocal = facts.values.references.groupMap(_.local)(_.node)
    def counted(path: String, typeName: String): Boolean = production(path) && !allowed(typeName)
    val captured = facts.values.locals.filter(local => local.held.mutable && local.fresh && counted(local.at.path, local.held.typeName))
      .filter(local => byLocal.get(local.key).exists(_.exists(inLater(callbacks, local, _, Later.Async))))
      .map(local => Hit(local.at.path, local.at.line, s"${local.name}: ${local.held.shown}: made here and used by code that runs " +
        "later, on another thread; hand that code an immutable copy, or let it make and own the value"))
    val keys = facts.values.keyed.filter((at, _) => production(at.path)).map((at, shown) =>
      Hit(at.path, at.line, s"$shown: a mutable value as a map key or set element; its hash moves when it changes"))
    val fields = facts.values.fields.filter(field => field.caseParameter && field.held.mutable && counted(field.at.path, field.held.typeName))
      .map(field => Hit(field.at.path, field.at.line, s"${field.key.drop(field.owner.length + 1)}: ${field.held.shown}: a mutable " +
        "value in a case class, shared by its equality, hash and copies; hold an immutable one"))
    (captured ++ keys ++ fields).distinct
  }

  /** The captured-var hits over the `production` sources: one a var and way it runs later. */
  def captured(facts: Facts, production: Set[String]): Vector[Hit] = {
    val callbacks = new Callbacks(facts.graph, MutableUses.Runnables.Unhanded)
    val byLocal = facts.values.references.groupMap(_.local)(_.node)
    facts.values.locals.filter(local => local.variable && production(local.at.path)).flatMap { local =>
      val nodes = byLocal.get(local.key).toVector.flatten.filterNot(_ == local.declaredIn)
      Later.values.toVector.filter(way => nodes.exists(inLater(callbacks, local, _, way))).map(way =>
        Hit(local.at.path, local.at.line, s"${local.name}: a var used by code that runs ${wording(way)}; a fold, a scan or a " +
          "value handed on says it without a var"))
    }
  }

  private def wording(way: Later): String = way match {
    case Later.Async  => "later, on another thread or after its method returns"
    case Later.Lazy   => "in a lazy collection's later step"
    case Later.Effect => "inside an effect"
  }

  /** Whether code at `node` runs `way` later than `local`'s method: through the closures around it, or through a local
    * method that a closure running on another thread calls.
    */
  private def inLater(callbacks: Callbacks, local: Local, node: String, way: Later): Boolean = {
    val direct = callbacks.between(node, local.declaredIn)
    if (direct.nonEmpty) direct.contains(way)
    else way == Later.Async && throughLocal(callbacks, local.declaredIn, node, Set.empty)
  }

  @annotation.tailrec
  private def throughLocal(callbacks: Callbacks, stop: String, at: String, seen: Set[String]): Boolean =
    if (at == stop || seen(at)) false
    else
      callbacks.enclosing(at) match {
        case Some(around) =>
          // a closure has no callers; a local method's callers are the calls of it
          callbacks.callers.getOrElse(at, Nil).exists(caller => callbacks.between(caller, stop).contains(Later.Async)) ||
          throughLocal(callbacks, stop, around, seen + at)
        case None => false
      }
}
