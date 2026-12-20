package ratchets.bytecode.couplingfixture.infrastructure

// CouplingSpec's fixture for the layer table's `infrastructure` rows: a shared helper of the repository's own (state of
// its own, as a JDK atomic has; in `helpers`, the package the row names), a class holding one, and a data type taking
// one as a parameter.

import ratchets.bytecode.couplingfixture.infrastructure.helpers.TaskQueue

/** Holds a helper: a field of one is state, as a field of an `AtomicReference` is. */
final class Holder(runner: TaskQueue) {
  def run(task: Runnable): Unit = runner.submit(task)
}

/** Takes a helper as a parameter: data, whatever the helper is. */
final case class Order(id: Int) {
  def queue(runner: TaskQueue, task: Runnable): Unit = runner.submit(task)
}
