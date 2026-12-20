package ratchets.bytecode.couplingfixture.opaques

/** A top-level opaque type with its companion and nothing else: its holder `ShelfId$package` is the alias. */
opaque type ShelfId = String

object ShelfId {
  def apply(value: String): ShelfId = value
}
