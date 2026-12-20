package ratchets.bytecode.effectfixture.repo

import java.nio.file.{Files, Path}
import java.time.{Clock, Instant}

// MixedEffectsSpec's ADAPTERS: a source under a `repo` directory, which the spec's effect rules name. Their own IO is no
// effect site and no `effect` touch: their methods are the leaves.

/** A clock port and its one implementation. */
trait Stamps {
  def now(): Instant
}

final class ClockStamps(clock: Clock) extends Stamps {
  def now(): Instant = clock.instant()
}

/** A store port read by key, and the file store implementing it. */
trait Rows {
  def find(id: String): Option[String]
}

final class FileRows(root: Path) extends Rows {
  def find(id: String): Option[String] = Option.when(Files.exists(root.resolve(id)))(id)
  def touched(): Long = System.currentTimeMillis()
}

/** A screening store read by an operation's key, and a vendor gateway read by credential and path: ports whose calls
  * take a made object, a singleton's member and a concatenated path as their operands.
  */
trait Screenings {
  def byOperation(key: OperationKey): List[String]
}

final class FileScreenings extends Screenings {
  def byOperation(key: OperationKey): List[String] =
    if (Files.exists(Path.of(key.toString))) List(key.toString) else Nil
}

enum OperationKey {
  case Payment(id: String)
  case Creation(id: String)
}

sealed trait Role

object Role {
  case object Wallets extends Role
  case object Controls extends Role
}

trait Gateway {
  def get(role: Role, path: String): Option[String]
  def getPage(role: Role, path: String, filter: Map[String, String]): Option[String]
}

final class FileGateway extends Gateway {
  def get(role: Role, path: String): Option[String] = Option.when(Files.exists(Path.of(path)))(role.toString)
  def getPage(role: Role, path: String, filter: Map[String, String]): Option[String] =
    Option.when(Files.exists(Path.of(path)))(role.toString + filter)
}
