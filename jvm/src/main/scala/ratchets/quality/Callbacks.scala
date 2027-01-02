package ratchets.quality

import MutableUses.{ClosureNode, Graph, Later, Runnables}

/** Which code runs later, over the repository's [[MutableUses.Graph]].
  *
  * A closure runs later when the library it is handed to says so (a Future's combinator, an executor, a scheduler, a
  * stream stage, a lazy collection's step, an effect), when it is a `Runnable` / `Callable` / `TimerTask` (wherever it
  * is handed, or only when handed to no call: `runnables`), or when it is handed to one of the repository's own methods whose function parameter is run later: handed on
  * to such a call, or used inside a closure that runs later (settled over the repository, a few rounds deep).
  *
  * The code REACHED from callbacks: the closures that run on another thread or later, the `run`-like members a thread
  * calls by name, and what they call, method by method, through the methods that have a body. A call of an abstract
  * method does not fan out to every implementation: that reach would be most of the code.
  */
final private[quality] class Callbacks(graph: Graph, runnables: Runnables) {

  private val closures: Map[String, ClosureNode] = graph.closures.map(closure => closure.id -> closure).toMap
  private val parents: Map[String, String] = graph.parents.map(parent => parent.method -> parent.parent).toMap
  private val concrete: Set[String] = graph.methods.filter(_.concrete).map(_.key).toSet

  /** The Rounds of the settling: a function handed down this many methods is still seen. */
  private val Rounds = 6

  /** Each own method's function parameter (method, index) that the method runs later, and how. */
  val laterParameters: Map[(String, Int), Later] = settled(Map.empty, Rounds)

  /** When `closure` runs. */
  def laterOf(closure: ClosureNode): Option[Later] = later(closure, laterParameters)

  /** The strongest way code at `node` runs later than `stop`, the node it is declared in: on another thread beats a lazy
    * step or an effect. None when every node between runs in line.
    */
  def between(node: String, stop: String): Option[Later] = climbed(node, stop, laterParameters)

  /** The nodes reached from callbacks. */
  lazy val reached: Set[String] = {
    val roots = graph.closures.filter(laterOf(_).contains(Later.Async)).map(_.id) ++ graph.methods.filter(_.root).map(_.key)
    val inLine = graph.closures.filterNot(laterOf(_).contains(Later.Async)).map(closure => closure.parent -> closure.id)
    val calls = graph.calls.filter(call => concrete(call.to)).map(call => call.from -> call.to)
    val edges = (inLine ++ calls).groupMap(_._1)(_._2)
    walked(roots.toList, roots.toSet, edges)
  }

  /** The nodes that call each node. */
  lazy val callers: Map[String, Seq[String]] = graph.calls.groupMap(_.to)(_.from)

  /** The node around `node`: a closure's, or a local method's. */
  def enclosing(node: String): Option[String] = closures.get(node).map(_.parent).orElse(parents.get(node))

  @annotation.tailrec
  private def walked(pending: List[String], seen: Set[String], edges: Map[String, Seq[String]]): Set[String] = pending match {
    case Nil => seen
    case node :: rest =>
      val next = edges.getOrElse(node, Nil).filterNot(seen) // a node with no edges calls nothing the reach follows
      walked(next.toList ++ rest, seen ++ next, edges)
  }

  private def later(closure: ClosureNode, known: Map[(String, Int), Later]): Option[Later] = {
    val runsLater = closure.runnable && (runnables == Runnables.Anywhere || closure.callee == "-")
    closure.later.orElse(Option.when(runsLater)(Later.Async)).orElse(known.get((closure.callee, closure.index)))
  }

  @annotation.tailrec
  private def settled(known: Map[(String, Int), Later], rounds: Int): Map[(String, Int), Later] = {
    val next = graph.functionUses.foldLeft(known) { (sofar, use) =>
      val found =
        if (use.index >= 0) use.later.orElse(sofar.get((use.to, use.index))) else climbed(use.to, use.method, sofar)
      val key = (use.method, use.parameter)
      // on another thread is the strongest: once found, it stays
      if (sofar.get(key).contains(Later.Async)) sofar else found.fold(sofar)(sofar.updated(key, _))
    }
    if (next == known || rounds == 0) next else settled(next, rounds - 1)
  }

  private def climbed(node: String, stop: String, known: Map[(String, Int), Later]): Option[Later] =
    climbedFrom(node, stop, known, Set.empty, None)

  /** The walk up from `at`: a closure's way, then its parent's; a local method's parent; Async ends it. */
  @annotation.tailrec
  private def climbedFrom(at: String, stop: String, known: Map[(String, Int), Later], seen: Set[String], found: Option[Later])
      : Option[Later] = {
    val way = closures.get(at).flatMap(later(_, known))
    val up = closures.get(at).map(_.parent).orElse(parents.get(at))
    if (at == stop || seen(at)) found
    else if (way.contains(Later.Async)) way
    else
      up match {
        case Some(next) => climbedFrom(next, stop, known, seen + at, found.orElse(way))
        case None       => found.orElse(way)
      }
  }
}
