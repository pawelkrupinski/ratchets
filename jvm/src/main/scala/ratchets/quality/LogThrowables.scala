package ratchets.quality

import java.nio.file.Path

import scala.quoted.Quotes

import ListAppends.{Hit, Result}

/** The Throwables interpolated into a scala-logging message. scala-logging's Logger macros rewrite
  * `logger.error(s"x: $e")` to slf4j `error("x: {}", e)`, and slf4j takes a trailing Throwable argument as THE EXCEPTION,
  * not as a value for the `{}`: the line logged reads `x: {}` and the text appears only in the stack trace (measured
  * 2026-12-27 in a consumer, three call sites). The remedy is the cause argument (`logger.error("x", e)`) or the text
  * itself (`s"x: ${e.getMessage}"`). The rule needs the interpolated value's STATIC type, which source text does not
  * carry, so it reads the compiled code ([[TastyRules]]), typed by the compiler itself.
  *
  * A HIT is a call of `error`, `warn`, `info`, `debug` or `trace` on a receiver whose static type is a
  * `com.typesafe.scalalogging.Logger` (so the `LazyLogging` and `StrictLogging` members too), whose message (the only argument, or the one after a
  * Marker: the calls scala-logging's macro rewrites) is a string interpolation (`s"..."`, `f"..."`, `raw"..."`) with an argument whose static type is a subtype of
  * `java.lang.Throwable`. A Throwable that is the trailing cause argument (`logger.error(s"x: $n", e)`), a call with arguments (`logger.error(s"x: $e", n)`: the macro keeps its message as it is), a message built
  * from `e.getMessage`, a non-Throwable interpolated value and a method of another type named `error` are not hits.
  * WHAT IT CANNOT SEE: `LoggerTakingImplicit` (its methods take an implicit context), and a build without scala-logging
  * on the classpath reads no hit at all.
  */
object LogThrowables {

  /** The Logger methods whose message goes through the macro. */
  val Levels: Set[String] = Set("error", "warn", "info", "debug", "trace")

  /** The string interpolators: a Throwable among their arguments is the hit. */
  val Interpolators: Set[String] = Set("s", "f", "raw")

  private val LoggerClass = "com.typesafe.scalalogging.Logger"
  private val MarkerClass = "org.slf4j.Marker"
  private val StringContextClass = "scala.StringContext"

  /** The rows bin/quality_ratchet.py holds: the vacuity floor's count, the limit, then a row per source holding a hit. */
  def rows(result: Result): Seq[String] =
    Seq(s"scanned\tlog-interpolated-throwable-tasty-files\t${result.tastyFiles}", "limit\tlog-interpolated-throwable\t0") ++
      result.hits
        .groupBy(_.path)
        .toSeq
        .sortBy(_._1)
        .map((path, hits) => s"log-interpolated-throwable\t$path\t${hits.size}")

  /** One line a hit for bin/ratchet-explain: `log-interpolated-throwable<TAB><path><TAB>finding<TAB><path>:<line><TAB><level>`. */
  def explained(result: Result): Seq[String] =
    result.hits.map(hit =>
      s"log-interpolated-throwable\t${hit.path}\tfinding\t${hit.path}:${hit.line}\t${hit.call}: pass the exception as the cause argument or interpolate its message")

  /** The rule over one compilation unit's TASTy; [[TastyRules]] runs it beside the other rules in one pass. */
  private[quality] object Rule extends TastyRules.UnitRule {
    val label = "log-interpolated-throwable"

    def hits(using quotes: Quotes)(root: Path, unit: quotes.reflect.Tree): Vector[Hit] = {
      import quotes.reflect.*
      scala.util.Try(Symbol.requiredClass(LoggerClass)).toOption.fold(Vector.empty[Hit])(logger =>
        unitHits(root, unit, logger, TypeRepr.of[Throwable], Symbol.requiredClass(StringContextClass)))
    }
  }

  private def unitHits(using quotes: Quotes)(
      root: Path,
      unit: quotes.reflect.Tree,
      loggerClass: quotes.reflect.Symbol,
      throwable: quotes.reflect.TypeRepr,
      stringContext: quotes.reflect.Symbol): Vector[Hit] = {
    import quotes.reflect.*
    val unitSource = unit.pos.sourceFile.path
    val found = Vector.newBuilder[Hit]
    val seen = scala.collection.mutable.Set.empty[Int]
    def note(call: Tree): Unit =
      logCall(call, loggerClass, throwable, stringContext)
        .filter(_ => call.pos.sourceFile.path == unitSource && seen.add(call.pos.start))
        .foreach(level => found += Hit(ListAppends.relative(root, unitSource), call.pos.startLine + 1, level))
    val traverser = new TreeTraverser {
      override def traverseTree(tree: Tree)(owner: Symbol): Unit = {
        tree match {
          case Inlined(Some(call), _, _) => note(call)
          case Apply(_, _)               => note(tree)
          case _                         => ()
        }
        super.traverseTree(tree)(owner)
      }
    }
    traverser.traverseTree(unit)(Symbol.spliceOwner)
    found.result()
  }

  /** The level when `call` is a Logger call whose message interpolates a Throwable. */
  private def logCall(using quotes: Quotes)(
      call: quotes.reflect.Tree,
      loggerClass: quotes.reflect.Symbol,
      throwable: quotes.reflect.TypeRepr,
      stringContext: quotes.reflect.Symbol): Option[String] = {
    import quotes.reflect.*
    call match {
      case Apply(function, arguments) =>
        selection(function) match {
          case Select(receiver, level) if Levels.contains(level) && receiver.tpe.widen.dealias.derivesFrom(loggerClass) =>
            messageOf(arguments)
              .filter(interpolatesThrowable(_, throwable, stringContext))
              .map(_ => level)
          case _ => None
        }
      case _ => None
    }
  }

  /** The message of a call the macro rewrites: the one argument, or the one after a leading slf4j Marker. The calls with a
    * cause (`error(message, cause)`) or with arguments (`error(message, a, b)`) pass the message on as it is.
    */
  private def messageOf(using quotes: Quotes)(arguments: List[quotes.reflect.Term]): Option[quotes.reflect.Term] = {
    import quotes.reflect.*
    arguments match {
      case List(message) => Some(message)
      case List(marker, message) if marker.tpe.widen.derivesFrom(Symbol.requiredClass(MarkerClass)) => Some(message)
      case _ => None
    }
  }

  /** Whether `message` is `s"..."`, `f"..."` or `raw"..."` with an argument typed as a (non-empty) Throwable subtype. */
  private def interpolatesThrowable(using quotes: Quotes)(
      message: quotes.reflect.Term,
      throwable: quotes.reflect.TypeRepr,
      stringContext: quotes.reflect.Symbol): Boolean = {
    import quotes.reflect.*
    message match {
      case Inlined(_, _, expansion) => interpolatesThrowable(expansion, throwable, stringContext)
      case Typed(expression, _)     => interpolatesThrowable(expression, throwable, stringContext)
      case Apply(function, arguments) =>
        selection(function) match {
          case Select(context, name) if Interpolators.contains(name) && context.tpe.widen.derivesFrom(stringContext) =>
            interpolated(arguments).exists(isThrowable(_, throwable))
          case _ => false
        }
      case _ => false
    }
  }

  /** A call's function without its type application (`f` takes one, `s` and `raw` none). */
  private def selection(using quotes: Quotes)(function: quotes.reflect.Term): quotes.reflect.Term = {
    import quotes.reflect.*
    function match {
      case TypeApply(inner, _) => inner
      case other               => other
    }
  }

  private def interpolated(using quotes: Quotes)(arguments: List[quotes.reflect.Term]): List[quotes.reflect.Term] = {
    import quotes.reflect.*
    arguments match {
      case List(Typed(Repeated(values, _), _)) => values
      case values                              => values
    }
  }

  private def isThrowable(using quotes: Quotes)(value: quotes.reflect.Term, throwable: quotes.reflect.TypeRepr): Boolean = {
    import quotes.reflect.*
    val valueType = value.tpe.widen
    !(valueType =:= TypeRepr.of[Nothing]) && !(valueType =:= TypeRepr.of[Null]) && valueType <:< throwable
  }
}
