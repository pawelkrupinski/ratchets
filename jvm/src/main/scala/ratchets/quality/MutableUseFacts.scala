package ratchets.quality

import java.nio.file.Path

import scala.collection.mutable
import scala.quoted.*

import MutableUses.*

/** Reads one compilation unit's [[MutableUses]] facts; [[TastyRules]] hands it each unit beside the other rules. */
private[quality] object MutableUseFacts {

  def of(using quotes: Quotes)(root: Path, unit: quotes.reflect.Tree): Facts = {
    val source = unit.pos.sourceFile.path
    new UnitReader[quotes.type](quotes)(ListAppends.relative(root, source), source).read(unit)
  }

  /** The members that add to a collection, by the names the Scala and Java collections share. */
  private val Grows = Set(
    "+=", "++=", "addOne", "addAll", "append", "appendAll", "prepend", "prependAll", "+=:", "++=:", "add", "put", "update",
    "addBinding", "insert", "insertAll", "enqueue", "enqueueAll", "push", "pushAll", "addFirst", "addLast", "offer", "putAll",
    "merge", "compute")

  /** The members that fill a memo: a value kept the first time it is asked for. */
  private val Memos = Set("computeIfAbsent", "getOrElseUpdate", "putIfAbsent")

  /** The members that change a collection some other way: remove, clear, sort, replace. */
  private val Changes = Set(
    "-=", "--=", "subtractOne", "subtractAll", "remove", "removeAll", "clear", "filterInPlace", "mapValuesInPlace", "dequeue",
    "dequeueAll", "pop", "popAll", "trimStart", "trimEnd", "patchInPlace", "sortInPlace", "set", "poll", "removeFirst", "removeLast",
    "retainAll", "removeIf", "replaceAll", "clearAndShrink", "reduceToSize", "dropInPlace", "takeInPlace", "sliceInPlace",
    "updateWith", "flatMapInPlace", "setLength", "delete", "deleteCharAt", "setCharAt")

  /** `x = x <op> y`: the var only grows. */
  private val GrowingOperators = Set(
    "+", "++", ":+", "+:", "::", ":::", "|", "++:", "appended", "prepended", "incl", "concat", "union", "updated", "max", "min", "-")

  /** The types whose methods run the closures handed to them later, by a base class of the receiver. */
  private val LaterReceivers: Seq[(String, Later)] = Seq(
    "scala.concurrent.Future" -> Later.Async, "scala.collection.Iterator" -> Later.Lazy, "scala.collection.View" -> Later.Lazy,
    "scala.collection.immutable.LazyList" -> Later.Lazy, "zio.ZIO" -> Later.Effect, "zio.stream.ZStream" -> Later.Async,
    "org.apache.pekko.stream.scaladsl.FlowOps" -> Later.Async, "org.apache.pekko.stream.scaladsl.Source" -> Later.Async,
    "org.apache.pekko.stream.scaladsl.Sink" -> Later.Async, "akka.stream.scaladsl.FlowOps" -> Later.Async,
    "akka.stream.scaladsl.Source" -> Later.Async, "org.mongodb.scala.Observable" -> Later.Async,
    "org.reactivestreams.Publisher" -> Later.Async, "java.util.concurrent.CompletionStage" -> Later.Async,
    "java.util.concurrent.Executor" -> Later.Async, "scala.concurrent.ExecutionContext" -> Later.Async,
    "java.util.Timer" -> Later.Async, "org.apache.pekko.actor.Scheduler" -> Later.Async, "akka.actor.Scheduler" -> Later.Async,
    "scala.concurrent.Promise" -> Later.Async)

  /** The library calls whose closures run on another thread or later, by the callee's full name. */
  private val AsyncCallees = Seq(
    "scala.concurrent.Future", "scala.concurrent.Promise", "scala.concurrent.ExecutionContext", "java.util.Timer",
    "java.lang.Thread.<init>", "org.apache.pekko.stream", "akka.stream", "org.apache.pekko.actor.Scheduler", "akka.actor.Scheduler",
    "org.mongodb.scala", "com.mongodb.reactivestreams", "org.reactivestreams", "zio.stream", "java.util.concurrent.Flow",
    "com.github.benmanes.caffeine.cache.Caffeine.build", "play.api.libs.concurrent", "java.util.concurrent.Executor.",
    "java.util.concurrent.ExecutorService.", "java.util.concurrent.ScheduledExecutorService.",
    "java.util.concurrent.CompletableFuture", "java.util.concurrent.CompletionStage.", "java.util.concurrent.ForkJoinPool.",
    "java.util.concurrent.ThreadPoolExecutor.", "java.util.concurrent.ScheduledThreadPoolExecutor.",
    "java.util.concurrent.AbstractExecutorService.")

  /** The lazy collections' members that keep a closure for a later step. */
  private val LazyMembers = Set(
    "map", "flatMap", "filter", "filterNot", "collect", "takeWhile", "dropWhile", "withFilter", "tapEach", "scanLeft", "zip",
    "zipWith", "concat", "++", "distinctBy", "flatten", "partition", "grouped", "sliding", "iterate", "continually", "unfold",
    "tabulate", "fill", "lazyZip", "span", "padTo", "patch", "appendedAll", "prependedAll", "zipAll")

  private val LazyCompanions = Seq("scala.collection.Iterator$.", "scala.collection.immutable.LazyList$.")

  /** A closure of these types is made to run on another thread or later, whoever it is handed to. */
  private val RunLater = Set("java.lang.Runnable", "java.util.concurrent.Callable", "java.util.TimerTask")

  /** The classes a thread calls by a member's name, and those members. */
  private val RootBases = Set(
    "java.lang.Runnable", "java.util.TimerTask", "java.util.concurrent.Callable", "org.reactivestreams.Subscriber",
    "org.mongodb.scala.Observer", "java.lang.Thread")

  private val RootMembers = Set("run", "call", "onNext", "onComplete", "onError", "onSubscribe")

  private val StreamBases = Set("java.io.Reader", "java.io.Writer", "java.io.InputStream", "java.io.OutputStream")

  private val Keyed = Set("scala.collection.Map", "scala.collection.Set", "java.util.Map", "java.util.Set")

  /** What holds a value to be read later: a mutable collection, a java.util collection or map, an array, a builder, a
    * string builder. A concurrent collection is a hand-over between threads, not counted here.
    */
  private[quality] def isMutable(using quotes: Quotes)(written: quotes.reflect.TypeRepr): Boolean = {
    val meant = written.widenByName.widen.dealias
    val bases = meant.classSymbol.toSeq.flatMap(_ => meant.baseClasses.map(_.fullName))
    val concurrent = bases.exists(name => name.startsWith("scala.collection.concurrent.") || name.startsWith("java.util.concurrent."))
    !concurrent && bases.exists(name =>
      name == "scala.Array" || name.startsWith("scala.collection.mutable.") || name == "java.lang.AbstractStringBuilder" ||
        name == "java.util.Collection" || name == "java.util.Map")
  }

  /** Reads one unit, by one thread; the facts are complete once `read` returns. */
  final private class UnitReader[Q <: Quotes](val quotes: Q)(path: String, sourcePath: String) {
    import quotes.reflect.*
    private given quotes.type = quotes
    private given CanEqual[Symbol, Symbol] = CanEqual.derived

    private val methods = Vector.newBuilder[Method]
    private val closures = Vector.newBuilder[ClosureNode]
    private val calls = Vector.newBuilder[Call]
    private val parents = Vector.newBuilder[Parent]
    private val functionUses = Vector.newBuilder[FunctionUse]
    private val fields = Vector.newBuilder[Field]
    private val writes = Vector.newBuilder[Write]
    private val locals = Vector.newBuilder[Local]
    private val references = Vector.newBuilder[Reference]
    private val streams = Set.newBuilder[String]
    private val keyed = Vector.newBuilder[(Place, String)]
    private val localKeys = mutable.HashMap.empty[Symbol, String]
    private val functionParameters = mutable.HashMap.empty[Symbol, (String, Int)]
    /** The node the walk is in; one reader walks one unit on one thread. */
    private val nodes = mutable.Stack(s"file:$path")

    def read(unit: Tree): Facts = {
      Walk.traverseTree(unit)(Symbol.spliceOwner)
      Facts(
        Graph(methods.result(), closures.result(), calls.result(), parents.result(), functionUses.result()),
        Values(fields.result(), writes.result(), locals.result(), references.result(), streams.result(), keyed.result()))
    }

    private def node: String = nodes.top

    private def within(inner: String)(body: => Unit): Unit = {
      nodes.push(inner)
      try body
      finally { val _ = nodes.pop() }
    }

    private def place(tree: Tree): Place = Place(path, tree.pos.startLine + 1)

    private def held(written: TypeRepr): Held = {
      val meant = written.widenByName.dealias
      Held(written.show(using Printer.TypeReprShortCode), meant.typeSymbol.name, isMutable(written))
    }

    private def key(symbol: Symbol): String = TastyCalls.methodKey(symbol, sourcePath)

    private def isField(symbol: Symbol): Boolean = !symbol.isNoSymbol && symbol.owner.isClassDef && symbol.isValDef

    private def bare(tree: Tree): Tree = TastyCalls.bare(using quotes)(tree)

    private def closureOf(tree: Tree): Option[(DefDef, Option[TypeRepr])] = bare(tree) match {
      case Block(List(body: DefDef), closure: Closure) if body.name == "$anonfun" => Some((body, closure.tpeOpt))
      case _                                                                      => None
    }

    private def closureId(tree: Tree, shape: String): String = s"$path:${tree.pos.start}:$shape"

    /** When the library a closure is handed to runs it, by the callee's name and the receiver's type. */
    private def laterOf(function: Term): Option[Later] = {
      val symbol = function.symbol
      val full = s"${symbol.owner.fullName}.${symbol.name}"
      val byReceiver = receiverLater(function)
      val effect = (full.startsWith("zio.") && !full.startsWith("zio.stream")) || byReceiver.contains(Later.Effect)
      val async = byReceiver.contains(Later.Async) || AsyncCallees.exists(full.startsWith)
      val lazyStep = LazyMembers(symbol.name) && (byReceiver.contains(Later.Lazy) || LazyCompanions.exists(full.startsWith))
      Seq(effect -> Later.Effect, async -> Later.Async, lazyStep -> Later.Lazy).collectFirst { case (true, way) => way }
    }

    /** When the type of a call's receiver runs what it is handed. */
    private def receiverLater(function: Term): Option[Later] = function match {
      case Select(receiver, _) =>
        val bases = receiver.tpe.widen.dealias.baseClasses.map(_.fullName).toSet
        LaterReceivers.collectFirst { case (base, later) if bases(base) => later }
      case _ => None
    }

    private def runnable(written: Option[TypeRepr]): Boolean = written.exists(sam => RunLater(sam.typeSymbol.fullName))

    private def classDeclared(definition: ClassDef): Unit = {
      val symbol = definition.symbol
      val bases = symbol.typeRef.baseClasses.map(_.fullName).toSet
      if (bases.exists(StreamBases)) streams += symbol.fullName
      within(s"init:${symbol.fullName}")(Walk.walkChildren(definition))
    }

    private def valueDeclared(value: ValDef): Unit = {
      val symbol = value.symbol
      val variable = symbol.flags.is(Flags.Mutable)
      val what = held(value.tpt.tpe)
      keyedBy(value.tpt.tpe, value.tpt)
      if (variable || what.mutable) {
        if (symbol.owner.isClassDef)
          fields += Field(s"${symbol.owner.fullName}#${symbol.name}", symbol.owner.fullName, variable, place(value),
            symbol.owner.flags.is(Flags.Case) && symbol.flags.is(Flags.ParamAccessor), what)
        else {
          localKeys(symbol) = s"$path:${value.pos.start}:${symbol.name}"
          locals += Local(localKeys(symbol), symbol.name, variable, value.rhs.exists(fresh), node, place(value), what)
        }
      }
      value.rhs.foreach(Walk.traverseTree(_)(symbol))
    }

    /** A value made here, not another value named or selected. */
    private def fresh(right: Term): Boolean = bare(right) match {
      case name: Ident             => name.symbol.isDefDef
      case select @ Select(_, _)   => select.symbol.isDefDef
      case _                       => true
    }

    private def methodDeclared(method: DefDef): Unit = {
      val symbol = method.symbol
      val inner = if (symbol.isClassConstructor) s"init:${symbol.owner.fullName}" else key(symbol)
      val ownerBases = if (symbol.owner.isClassDef) symbol.owner.typeRef.baseClasses.map(_.fullName).toSet else Set.empty[String]
      methods += Method(inner, symbol.owner.fullName, method.rhs.nonEmpty, RootMembers(symbol.name) && ownerBases.exists(RootBases))
      if (!symbol.owner.isClassDef) parents += Parent(inner, node)
      method.termParamss.flatMap(_.params).zipWithIndex.foreach { (parameter, index) =>
        if (isFunction(parameter.tpt.tpe)) functionParameters(parameter.symbol) = (inner, index)
        keyedBy(parameter.tpt.tpe, parameter.tpt)
      }
      within(inner) {
        keyedBy(method.returnTpt.tpe, method.returnTpt)
        method.rhs.foreach(Walk.traverseTree(_)(symbol))
      }
    }

    private def isFunction(written: TypeRepr): Boolean = written match {
      case ByNameType(_) => true
      case other         => other.widen.dealias.isFunctionType
    }

    /** A map or set type whose key or element is itself mutable. */
    private def keyedBy(written: TypeRepr, at: Tree): Unit = {
      val meant = written.widen.dealias
      val bases = meant.classSymbol.toSeq.flatMap(_ => meant.baseClasses.map(_.fullName))
      if (bases.exists(Keyed) && meant.typeArgs.headOption.exists(isMutable))
        keyed += ((place(at), written.show(using Printer.TypeReprShortCode)))
    }

    private def called(call: Apply, owner: Symbol): Unit = {
      val (function, arguments) = TastyCalls.flattened(call)
      // a polymorphic function value's `apply` names no method
      val symbol = function.symbol
      val callee = if (symbol.isNoSymbol) "-" else if (symbol.isClassConstructor) s"init:${symbol.owner.fullName}" else key(symbol)
      if (!symbol.isNoSymbol && !library(symbol)) calls += Call(node, callee)
      function match {
        case Select(receiver, name) => written(receiver, name)
        case _                      => ()
      }
      val byName = parameterTypes(function.tpe.widen).map {
        case ByNameType(_) => true
        case _             => false
      }
      val later = if (symbol.isNoSymbol) None else laterOf(function)
      arguments.zipWithIndex.foreach((argument, index) => handed(argument, callee, index, later, byName.lift(index).contains(true), owner))
      Walk.traverseTree(function)(owner)
    }

    private def library(symbol: Symbol): Boolean = {
      val owner = symbol.owner.fullName
      owner.startsWith("scala.") || owner.startsWith("java.") || owner.startsWith("javax.")
    }

    private def parameterTypes(written: TypeRepr): List[TypeRepr] = written match {
      case PolyType(_, _, result)             => parameterTypes(result)
      case MethodType(_, parameters, result)  => parameters ++ parameterTypes(result)
      case _                                  => Nil
    }

    /** One argument of a call to `callee`: a closure or by-name argument is a node of its own, a function parameter handed
      * on is a use of it.
      */
    private def handed(argument: Term, callee: String, index: Int, later: Option[Later], byName: Boolean, owner: Symbol): Unit =
      closureOf(argument) match {
        case Some((body, sam)) =>
          val id = closureId(argument, "lam")
          closures += ClosureNode(id, node, callee, index, later, runnable(sam))
          within(id)(body.rhs.foreach(Walk.traverseTree(_)(owner)))
        case None =>
          bare(argument) match {
            case name: Ident if functionParameters.contains(name.symbol) =>
              val (method, parameter) = functionParameters(name.symbol)
              functionUses += FunctionUse(method, parameter, callee, index, later)
            case _ => ()
          }
          if (byName) {
            val id = closureId(argument, "bn")
            closures += ClosureNode(id, node, callee, index, later, runnable = false)
            within(id)(Walk.traverseTree(argument)(owner))
          } else Walk.traverseTree(argument)(owner)
      }

    /** A member `name` called on `receiver`: a write when the receiver is a field holding a mutable value. */
    private def written(receiver: Term, name: String): Unit = {
      val symbol = bare(receiver).symbol
      if (isField(symbol) && isMutable(receiver.tpe) && (Grows(name) || Memos(name) || Changes(name)))
        writes += Write(s"${symbol.owner.fullName}#${symbol.name}", node, Grows(name), Memos(name))
    }

    private def assigned(assignment: Assign, owner: Symbol): Unit = {
      val symbol = assignment.lhs.symbol
      // what is assigned is a var: a local one of this unit, or a class's
      localKeys.get(symbol) match {
        case Some(local) => references += Reference(local, node)
        case None        => writes += Write(s"${symbol.owner.fullName}#${symbol.name}", node, grows(symbol, assignment.rhs), memo = false)
      }
      Walk.traverseTree(assignment.rhs)(owner)
      assignment.lhs match {
        case Select(qualifier, _) => Walk.traverseTree(qualifier)(owner)
        case _                    => ()
      }
    }

    /** `x = x + y`, `x = y :: x`, `x = x max y` (an extension's call takes `x` as an argument): the var only accumulates. */
    private def grows(variable: Symbol, right: Term): Boolean = bare(right) match {
      case call: Apply =>
        val (function, arguments) = TastyCalls.flattened(call)
        val operands = function match {
          case Select(receiver, operator) if GrowingOperators(operator) => receiver :: arguments
          case _                                                        => Nil
        }
        operands.exists(operand => bare(operand).symbol == variable)
      case _ => false
    }

    private def referenced(name: Ident): Unit =
      if (localKeys.contains(name.symbol)) references += Reference(localKeys(name.symbol), node)
      else functionParameters.get(name.symbol).foreach((method, parameter) => functionUses += FunctionUse(method, parameter, node, -1, None))

    private object Walk extends TreeTraverser {
      def walkChildren(tree: Tree): Unit = traverseTreeChildren(tree)(tree.symbol)

      override def traverseTree(tree: Tree)(owner: Symbol): Unit = tree match {
        case definition: ClassDef                                 => classDeclared(definition)
        case value: ValDef if !value.symbol.isNoSymbol            => valueDeclared(value)
        case method: DefDef if method.name != "$anonfun"          => methodDeclared(method)
        case closure @ Block(List(body: DefDef), _: quotes.reflect.Closure) if body.name == "$anonfun" => unhanded(closure, body, owner)
        case other                                                => used(other, owner)
      }

      /** A closure no call is handed: a value of its own. */
      private def unhanded(closure: Block, body: DefDef, owner: Symbol): Unit = {
        val id = closureId(closure, "lam")
        closures += ClosureNode(id, node, "-", -1, None, runnable(closureOf(closure).flatMap(_._2)))
        within(id)(body.rhs.foreach(traverseTree(_)(owner)))
      }

      private def used(tree: Tree, owner: Symbol): Unit = tree match {
        case call: Apply        => called(call, owner)
        case assignment: Assign => assigned(assignment, owner)
        case name: Ident        => referenced(name)
        case written: TypeTree  => keyedBy(written.tpe, written)
        case other              => traverseTreeChildren(other)(owner)
      }
    }
  }
}
