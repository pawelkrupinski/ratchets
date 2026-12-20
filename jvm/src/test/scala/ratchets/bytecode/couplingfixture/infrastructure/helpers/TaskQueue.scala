package ratchets.bytecode.couplingfixture.infrastructure.helpers

// CouplingSpec's fixture: the package an `infrastructure` row names (couplingfixture/infrastructure/Infrastructure.scala).

/** A shared helper: a queue of tasks, state of its own. */
final class TaskQueue {
  private val queue = new java.util.concurrent.ConcurrentLinkedQueue[Runnable]
  def submit(task: Runnable): Unit = { queue.add(task); () }
}
