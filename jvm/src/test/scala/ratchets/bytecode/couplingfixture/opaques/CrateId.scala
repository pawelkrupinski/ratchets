package ratchets.bytecode.couplingfixture.opaques

/** An opaque type with a top-level function beside it, which the holder holds too. */
opaque type CrateId = String

def crate(number: Int): CrateId = s"crate-$number"
