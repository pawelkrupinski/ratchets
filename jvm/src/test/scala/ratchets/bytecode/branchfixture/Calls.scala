package ratchets.bytecode.branchfixture

import scala.annotation.switch
import scala.concurrent.{ExecutionContext, Future}
import scala.util.Try

import ratchets.bytecode.branchfixture.repo.Store

// BranchChainSpec: each method reads one entry (`find` of one id) twice. Where no run executes both reads (the arms of a
// `match`, the two sides of an `if`, the two lambdas of one `fold`) it is no repeat; where one run does (a read after
// the branch, a loop, a `try` and its handler, lambdas handed to two calls) it is.

sealed trait Kind
object Kind {
  case object Deposit extends Kind
  case object Refund extends Kind
}

final class Arms(store: Store) {
  def ifElse(id: String, fresh: Boolean): Boolean =
    if (fresh)
      store.find(id)
    else
      !store.find(id)

  def matchArms(id: String, kind: Kind): Boolean = kind match {
    case Kind.Deposit =>
      deposit(id)
    case Kind.Refund =>
      refund(id)
  }
  // each arm builds a lambda reading: one run builds one of them, so runs one of them
  def lambdaArms(id: String, kind: Kind): Boolean = kind match {
    case Kind.Deposit =>
      Option(id).exists { x =>
        store.find(x)
      }
    case Kind.Refund =>
      Option(id).exists { x =>
        !store.find(x)
      }
  }

  // a dense `Int` match is a tableswitch, a sparse one a lookupswitch
  def dense(id: String, code: Int): Boolean = (code: @switch) match {
    case 1 =>
      store.find(id)
    case 2 =>
      !store.find(id)
    case 3 | 4 =>
      true
    case _ =>
      false
  }

  def sparse(id: String, code: Int): Boolean = (code: @switch) match {
    case 10 =>
      store.find(id)
    case 1000 =>
      !store.find(id)
    case 100000 | 7 =>
      true
    case _ =>
      false
  }

  // one fold runs one of its two lambdas
  def foldSides(id: String, fresh: Boolean): Boolean =
    Either
      .cond(fresh, id, id)
      .fold(
        x =>
          store.find(x),
        x =>
          !store.find(x))

  def foldOneLine(id: String, fresh: Boolean): Boolean = Either.cond(fresh, 1, 2).fold(_ => store.find(id), _ => !store.find(id))

  def optionFold(id: Option[String]): Boolean =
    id.fold(
      store.find("none"))(
      _ =>
        !store.find("none"))

  def tryFold(id: String): Boolean =
    Try(id.length).fold(
      _ =>
        store.find(id),
      _ =>
        !store.find(id))

  def transformed(id: String)(implicit ec: ExecutionContext): Future[Boolean] =
    Future
      .successful(1)
      .transform(
        _ =>
          store.find(id),
        e => {
          store.find(id)
          e
        })

  // a match inside ONE lambda: its control-flow graph keeps the arms apart
  def matchInLambda(id: String, kind: Option[Kind]): Boolean =
    kind.exists {
      case Kind.Deposit =>
        store.find(id)
      case Kind.Refund =>
        !store.find(id)
    }

  def deposit(id: String): Boolean = store.find(id)
  def refund(id: String): Boolean = !store.find(id)
}

final class Joined(store: Store) {
  def afterBranch(id: String, fresh: Boolean): Boolean = {
    val first =
      if (fresh)
        store.find(id)
      else
        false
    first && store.find(id)
  }

  def afterSwitch(id: String, code: Int): Boolean = {
    val first = (code: @switch) match {
      case 1 =>
        store.find(id)
      case 1000 =>
        false
      case 100000 | 7 =>
        true
      case _ =>
        true
    }
    first && store.find(id)
  }

  // two calls each run their lambda
  def mapThenFlatMap(id: String): Option[String] =
    Option(1)
      .map(_ =>
        store.find(id))
      .flatMap(found =>
        Option.when(found && store.find(id))(id))

  // two folds each run one of their lambdas: a side of the first and a side of the second both run
  def twoFolds(id: String, fresh: Boolean): Boolean = {
    val first = Either.cond(fresh, 1, 2).fold(_ => store.find(id), _ => false)
    val second = Either.cond(fresh, 1, 2).fold(_ => true, _ => store.find(id))
    first && second
  }

  def inLoop(id: String, times: Int): Int = {
    var n = 0
    var i = 0
    while (i < times) {
      if (i % 2 == 0)
        n += (if (store.find(id)) 1 else 0)
      else
        n -= (if (store.find(id)) 1 else 0)
      i += 1
    }
    n
  }

  // two different entries read in one run: no repeat
  def twoEntries(id: String): Boolean = {
    val found = store.find(id)
    found && store.count(id) > 0
  }

  // two calls on one line, each reaching a read of the same entry
  def oneLine(id: String): Boolean = once(id) && twice(id)
  def once(id: String): Boolean = store.find(id)
  def twice(id: String): Boolean = !store.find(id)

  // a callee holding no read of its own, reaching one through a call
  def viaWrapper(id: String): Boolean = wrapper(id) && store.find(id)
  def wrapper(id: String): Boolean = once(id)

  def retried(id: String): Boolean =
    try
      store.find(id)
    catch {
      case _: RuntimeException =>
        store.find(id)
    }
}
