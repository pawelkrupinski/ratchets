package ratchets.bytecode.effectfixture

import java.net.InetAddress
import java.time.{Clock, Instant}
import java.util.concurrent.Executor

import ratchets.bytecode.effectfixture.repo.{Gateway, OperationKey, Role, Rows, Screenings, Stamps}

// MixedEffectsSpec's shapes (project/MixedEffects.scala): every line holding an effect site ends with a site marker
// naming it, and no other line holds one. The spec reads these class files and this file's markers.

final class Refresher(rows: Rows, stamps: Stamps) {
  def refresh(id: String): Int = {
    val at = stamps.now() // site: port
    if (rows.find(id).isEmpty) 0 else at.getNano // site: read
  }
  def stamped(ids: Seq[String]): Seq[Instant] = ids.map(_ => stamps.now()) // site: lambda
  def handOver(pool: Executor): Unit = pool.execute(() => rows.find("a")) // site: task
  def direct(): Long = System.currentTimeMillis() // site: direct clock
  def environment(): Option[String] = sys.env.get("HOME") // site: environment
  def injected(clock: Clock): Instant = Instant.now(clock) // site: injected clock
  def resolved(host: String): InetAddress = InetAddress.getByName(host) // site: dns lookup
  def isPrivate(address: InetAddress): Boolean = address.isLoopbackAddress || address.isSiteLocalAddress
}

/** An endpoint interpreter's shape: `toRoute` keeps a request handler and runs it, after a read of its own, a request.
  */
final class Interpreter(rows: Rows) {
  def toRoute(handler: String => Int): String => Int =
    id => if (rows.find(id).isEmpty) 0 else handler(id) // site: interpreter's read
}

/** An interpreter reading nothing itself: a route it builds reaches IO only through the handler. */
final class PassThrough {
  def toRoute(handler: String => Int): String => Int = handler
}

/** A controller's shape: one member building two endpoints' handlers, and a third's through a def. */
final class Controller(rows: Rows, interpreter: Interpreter, passThrough: PassThrough) {
  val routes: Seq[String => Int] = Seq(
    interpreter.toRoute(id => rows.find(id).size), // site: handler
    interpreter.toRoute(id => rows.find(id).size), // site: second handler
    versioned // site: routes built elsewhere
  )
  private def versioned: String => Int = passThrough.toRoute(id => rows.find(id).size) // site: versioned handler
}

/** An interpreter taking a handler of any argument type, as `toRoute1` does: a method reference to a method taking a
  * `String` is built as a bridge casting the erased argument, calling the lambda that calls the method.
  */
final class GenericInterpreter {
  def toRouteOf[A](handler: A => Int): A => Int = handler
}

/** A controller whose handlers are method references: the first and second endpoints read once each, the third twice.
  */
final class MethodReferences(rows: Rows, interpreter: GenericInterpreter) {
  val routes: Seq[String => Int] = Seq(
    interpreter.toRouteOf(first), // site: route first
    interpreter.toRouteOf(second), // site: route second
    interpreter.toRouteOf(twice) // site: route twice
  )
  private def first(id: String): Int = rows.find(id).size // site: method reference first
  private def second(id: String): Int = rows.find(id).size // site: method reference second
  private def twice(id: String): Int = {
    val before = rows.find(id).size // site: method reference twice before
    before + rows.find(id).size // site: method reference twice after
  }
}

/** Reads whose operands are an object made in place, a singleton's member and a concatenated path. */
final class Keyed(screenings: Screenings, gateway: Gateway) {
  def screened(id: String, draft: String): Int =
    screenings.byOperation(OperationKey.Payment(id)).size + // site: key payment
      screenings.byOperation(OperationKey.Creation(draft)).size // site: key creation
  def listed(id: String): Int =
    screenings.byOperation(OperationKey.Payment(id)).size + // site: key payment first
      screenings.byOperation(OperationKey.Payment(id)).size // site: key payment second
  def vendor(id: String): Int =
    gateway.get(Role.Wallets, s"/vaults/$id").size + // site: vendor wallets
      gateway.get(Role.Controls, "/counterparties").size // site: vendor counterparties
  def vendorTwice(id: String): Int =
    gateway.get(Role.Wallets, s"/vaults/$id").size + // site: vendor wallets first
      gateway.get(Role.Wallets, s"/vaults/$id").size // site: vendor wallets second
  def vendorFiltered(id: String): Int = {
    val controls = gateway.getPage(Role.Controls, "/cp", Map("n" -> id) ++ Map("p" -> "2")) // site: filtered controls
    val wallets = gateway.getPage(Role.Wallets, s"/vaults/$id", Map.empty) // site: filtered wallets
    controls.size + wallets.size
  }
  def filteredTwice(id: String): Int = {
    val first = gateway.getPage(Role.Controls, "/cp", Map("n" -> id) ++ Map("p" -> "2")) // site: filtered first
    val second = gateway.getPage(Role.Controls, "/cp", Map("n" -> id) ++ Map("p" -> "2")) // site: filtered second
    first.size + second.size
  }
}

/** A call whose argument is made from a public field of a call's result (the parse cannot resolve the receiver). */
final class Chained(gateway: Gateway) {
  private def bounds(): java.awt.Dimension = new java.awt.Dimension(2, 3)
  def viaField(): Int = gateway.get(Role.Wallets, String.valueOf(bounds().width)).size // site: via field
}

/** A pure decision: no site. */
object Decide {
  def pick(a: Int): Int = if (a > 1) a else 0
}
