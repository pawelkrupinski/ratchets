package ratchets.bytecode.couplingfixture.written

import io.circe.Codec
import io.circe.generic.semiauto.deriveCodec

// DataCouplingSpec's fixture, the pair the data rules must tell apart: two case classes of the same fields, one whose
// bytecode a macro generated and one whose logic somebody wrote -- and what each names.

final case class TicketId(value: String) extends AnyVal

final case class Seat(row: Int, number: Int)
object Seat { implicit val codec: Codec[Seat] = deriveCodec[Seat] }

/** Five fields and a derived codec: hundreds of branches, none of them written. */
final case class DerivedTicket(id: Int, film: String, seat: Seat, price: Option[BigDecimal], paid: Boolean)
object DerivedTicket { implicit val codec: Codec[DerivedTicket] = deriveCodec[DerivedTicket] }

/** The same fields, and five methods deciding something of them (the sixth only builds a copy). */
final case class WrittenTicket(id: Int, film: String, seat: Seat, price: Option[BigDecimal], paid: Boolean) {
  def owed: BigDecimal = if (paid) BigDecimal(0) else price.getOrElse(BigDecimal(0))
  def label: String = if (film.isEmpty && id > 0) "untitled" else film
  def front: Boolean = seat.row < 3 || seat.number == 0
  def tier: Int = seat.row match {
    case 0          => 0
    case r if r < 5 => 1
    case _          => 2
  }
  def free: Boolean = paid && price.isEmpty
  def titled(title: String): WrittenTicket = copy(film = title.trim, price = price.map(_.setScale(2)), paid = true)
}

/** Names the id, never the seat its ticket's type brings along. */
final case class Receipt(ticket: TicketId, of: WrittenTicket) {
  def row: Int = of.seat.row
}
