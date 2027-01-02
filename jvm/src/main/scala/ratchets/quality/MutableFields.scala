package ratchets.quality

import ListAppends.Hit
import MutableUses.{Facts, Field, Write}

/** THE `mutable-field` KIND (opt-in: `opt-in<TAB>mutable-field`): a class's `var`, or a `val` holding a mutable
  * collection, used as one of two things a value should say instead. One hit a field, in production sources (test-kit
  * modules left out), read from the compiled code ([[MutableUses]]).
  *
  *   - SERVICE STATE CHANGED FROM CALLBACKS: written by code reached from callbacks ([[Callbacks]]: a closure a Future,
  *     an executor, a scheduler or a stream runs, a `Runnable`, or what those call), in a class no such code builds (so
  *     it outlives the callbacks).
  *   - AN ACCUMULATOR: only ever added to (an add, `x = x + y`), in a class built inside a method, where at least half of
  *     the class's written fields only grow: a fold spelled as an object.
  *
  * NOT COUNTED: a field written only while its object is built; one written only to fill a memo (`computeIfAbsent`,
  * `getOrElseUpdate`, `putIfAbsent`); the fields of a class named as a memo or cache, or as a test double (`Fake`,
  * `InMemory`, `Stub`, `Recording`, `Mock`, `NoOp`, `Probe`); the fields of a Reader, Writer or stream class (a cursor
  * over its input is what it is). A concurrent collection is a hand-over between threads, not counted.
  */
private[quality] object MutableFields {

  val Kind: String = "mutable-field"

  private val Skipped = Seq("Memo", "Cache", "Fake", "InMemory", "Stub", "Recording", "Mock", "NoOp", "Probe")

  /** The kind's hits over the `production` sources. */
  def hits(facts: Facts, production: Set[String]): Vector[Hit] = {
    val callbacks = new Callbacks(facts.graph, MutableUses.Runnables.Anywhere)
    val built = facts.graph.calls.filter(_.to.startsWith("init:")).groupMap(_.to.drop("init:".length))(_.from)
    val writes = facts.values.writes.filterNot(_.node.startsWith("init:")).groupBy(_.field)
    val counted = facts.values.fields.filter(field => production(field.at.path) && !skipped(field, facts.values.streams))
    val grownByClass = counted.groupBy(_.owner).view.mapValues(fields => grown(fields, writes)).toMap
    counted.flatMap { field =>
      val written = writes.getOrElse(field.key, Vector.empty) // a field no code writes after its object is built
      val builtIn = built.getOrElse(field.owner, Vector.empty) // a class the repository never builds itself
      if (written.isEmpty || written.forall(_.memo)) None
      else if (written.exists(write => callbacks.reached(write.node)) && !builtIn.exists(callbacks.reached))
        Some(Hit(field.at.path, field.at.line, s"${nameOf(field)}: ${field.held.shown}: service state changed from callbacks; " +
          "give it one owner (an atomic over an immutable value, or a queue its one writer drains)"))
      else
        Option.when(written.forall(_.grows) && builtIn.exists(inMethod) && grownByClass.get(field.owner).contains(true))(
          Hit(field.at.path, field.at.line, s"${nameOf(field)}: ${field.held.shown}: an accumulator in an object built per " +
            "call, only added to; fold into a value and return it"))
    }
  }

  private def nameOf(field: Field): String = field.key.drop(field.owner.length + 1)

  private def skipped(field: Field, streams: Set[String]): Boolean = {
    val short = field.owner.drop(field.owner.lastIndexOf('.') + 1)
    Skipped.exists(short.contains) || streams(field.owner)
  }

  /** Whether at least half of `fields` that are written after their object is built only grow. */
  private def grown(fields: Seq[Field], writes: Map[String, Vector[Write]]): Boolean = {
    val written = fields.flatMap(field => writes.get(field.key))
    written.count(_.forall(_.grows)) * 2 >= written.size
  }

  /** A node inside a method or closure, not a class's body. */
  private def inMethod(node: String): Boolean = !node.startsWith("init:") && !node.startsWith("file:")
}
