package ratchets.quality

import scala.quoted.*

/** What the TASTy kinds read of a call, in one place. */
private[quality] object TastyCalls {

  /** A call's function, its type arguments dropped, and the arguments of all its lists, in order. */
  def flattened(using quotes: Quotes)(call: quotes.reflect.Term): (quotes.reflect.Term, List[quotes.reflect.Term]) = {
    import quotes.reflect.*
    call match {
      case Apply(function, arguments) =>
        val (first, before) = flattened(function)
        (first, before ++ arguments)
      case TypeApply(function, _)     => flattened(function)
      case other                      => (other, Nil)
    }
  }

  /** A method's key, the same in every unit that names it: its class's full name, its name and its erased signature. A
    * method of an anonymous class, or of a class inside a method, is keyed by its place in `sourcePath` instead: two of
    * one scope share a name.
    */
  def methodKey(using quotes: Quotes)(symbol: quotes.reflect.Symbol, sourcePath: String): String =
    if (!named(symbol.owner)) s"$sourcePath:${symbol.pos.map(_.start).getOrElse(-1)}:${symbol.name}"
    else {
      val signature = symbol.signature
      s"${symbol.owner.fullName}.${symbol.name}(${signature.paramSigs.mkString(",")})${signature.resultSig}"
    }

  /** A class reached by name from its package: its members' full names are theirs alone. */
  private def named(using quotes: Quotes)(owner: quotes.reflect.Symbol): Boolean =
    owner.isPackageDef || (owner.isClassDef && !owner.isAnonymousClass && named(owner.owner))

  /** A tree without the wrappers around what it names: a named argument, a type ascription, an inlined or empty block. */
  def bare(using quotes: Quotes)(tree: quotes.reflect.Tree): quotes.reflect.Tree = {
    import quotes.reflect.*
    tree match {
      case NamedArg(_, value)     => bare(value)
      case Typed(value, _)        => bare(value)
      case Inlined(_, Nil, value) => bare(value)
      case Block(Nil, value)      => bare(value)
      case other                  => other
    }
  }
}
