package ratchets.quality

/** The facts the `mutable-field`, `escaping-mutable` and `captured-var` kinds read, gathered unit by unit
  * ([[MutableUseFacts]]) and joined over the repository: which closures run later (on another thread, in a lazy
  * collection, in an effect), what each piece of code calls and builds, and where mutable values are declared, written
  * and read.
  *
  * A NODE is a piece of code a fact happens in: a method (its key), a class's constructor and body (`init:<class>`), a
  * closure or a by-name argument (`<source>:<offset>:lam` / `:bn`).
  */
private[quality] object MutableUses {

  /** When a closure runs: on another thread or after its caller returned, inside a lazy collection's later step, or
    * inside an effect a runtime runs.
    */
  enum Later derives CanEqual {
    case Async, Lazy, Effect
  }

  /** A method: its node key, its class, where it is, whether it has a body, and whether a thread runs it by its name (a
    * `Runnable`'s `run`, a subscriber's `onNext`).
    */
  final case class Method(key: String, owner: String, concrete: Boolean, root: Boolean)

  /** A closure or by-name argument `id` inside node `parent`, handed to `callee`'s argument `index` (`-` and -1 for one
    * not handed to a call), when the library it is handed to runs it (when that is known from the library alone), and
    * whether it is a `Runnable`, `Callable` or `TimerTask`.
    */
  final case class ClosureNode(id: String, parent: String, callee: String, index: Int, later: Option[Later], runnable: Boolean)

  /** Which `Runnable`s run later: each one, wherever it is handed (a single writer's queue runs it on its own thread,
    * even when the caller waits for it), or only one not handed to a call (made to be run later by whoever it is given to).
    */
  enum Runnables derives CanEqual {
    case Anywhere, Unhanded
  }

  /** A call or a construction: node `from` runs `to` (a method's key, or `init:<class>`). */
  final case class Call(from: String, to: String)

  /** A method's function parameter: handed on (`to` is the callee's node and `index` its argument, `later` when the
    * library runs it), or referenced inside node `to` (`index` -1).
    */
  final case class FunctionUse(method: String, parameter: Int, to: String, index: Int, later: Option[Later])

  /** A class's field holding a var or a mutable value. */
  final case class Field(key: String, owner: String, variable: Boolean, at: Place, caseParameter: Boolean, held: Held)

  /** What a mutable value is: its type shown, its type's last name (what a `mutable-allowed` row names), and whether it
    * is mutable (a mutable collection, a java.util collection or map, an array, a builder).
    */
  final case class Held(shown: String, typeName: String, mutable: Boolean)

  /** A source position. */
  final case class Place(path: String, line: Int)

  /** A write to field `field` in node `node`: whether it only grows the value (an add, `x = x + y`), or fills a memo. */
  final case class Write(field: String, node: String, grows: Boolean, memo: Boolean)

  /** A method's local var or mutable value, `fresh` when made there (not an alias of another value). */
  final case class Local(key: String, name: String, variable: Boolean, fresh: Boolean, declaredIn: String, at: Place, held: Held)

  /** Local `local` read or written in node `node`. */
  final case class Reference(local: String, node: String)

  /** A local method `method` declared inside node `parent`. */
  final case class Parent(method: String, parent: String)

  /** The code's graph: methods, closures, calls, local methods' parents and function parameters' uses. */
  final case class Graph(methods: Vector[Method], closures: Vector[ClosureNode], calls: Vector[Call], parents: Vector[Parent],
      functionUses: Vector[FunctionUse]) {
    def ++(more: Graph): Graph = Graph(methods ++ more.methods, closures ++ more.closures, calls ++ more.calls,
      parents ++ more.parents, functionUses ++ more.functionUses)
  }

  /** The mutable values: fields and their writes, the classes built where, locals and their references, the streams
    * (Reader, Writer, InputStream, OutputStream classes), and the map or set types keyed by a mutable value.
    */
  final case class Values(fields: Vector[Field], writes: Vector[Write], locals: Vector[Local], references: Vector[Reference],
      streams: Set[String], keyed: Vector[(Place, String)]) {
    def ++(more: Values): Values = Values(fields ++ more.fields, writes ++ more.writes, locals ++ more.locals,
      references ++ more.references, streams ++ more.streams, keyed ++ more.keyed)
  }

  /** Every fact of some units. */
  final case class Facts(graph: Graph, values: Values) {
    def ++(more: Facts): Facts = Facts(graph ++ more.graph, values ++ more.values)
  }

  object Facts {
    val Empty: Facts = Facts(Graph(Vector.empty, Vector.empty, Vector.empty, Vector.empty, Vector.empty),
      Values(Vector.empty, Vector.empty, Vector.empty, Vector.empty, Set.empty, Vector.empty))
  }
}
