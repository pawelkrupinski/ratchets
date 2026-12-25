package ratchets.bytecode.branchfixture

import scala.annotation.switch

import ratchets.bytecode.branchfixture.repo.Store

// BranchChainSpec: each method reads one entry (`find` of one id) twice. Where no run executes both reads (the arms of a
// `match`, the two sides of an `if`) it is no repeat; where one run does (a read after the branch, a loop, a `try` and
// its handler) it is.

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
  def lambdaArms(id: String, kind: Kind): Option[Boolean] = kind match {
    case Kind.Deposit =>
      Option(id).map { x =>
        store.find(x)
      }
    case Kind.Refund =>
      Option(id).map { x =>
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

  // both of a fold's lambdas are built on every run: which one runs is the library's business
  def foldSides(id: String, fresh: Boolean): Boolean =
    Either
      .cond(fresh, id, id)
      .fold(
        x =>
          store.find(x),
        x =>
          !store.find(x))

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

  def retried(id: String): Boolean =
    try
      store.find(id)
    catch {
      case _: RuntimeException =>
        store.find(id)
    }
}
