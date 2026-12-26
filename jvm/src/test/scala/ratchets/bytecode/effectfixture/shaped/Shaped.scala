package ratchets.bytecode.effectfixture.shaped

// MixedEffectsSpec's fixture for the `adapter-by-shape port-with-io` rule: an implementation of a port doing IO itself
// (an adapter by its shape), an implementation of a port inherited through a sub-interface, an implementation of a lifecycle-only trait doing IO
// (no port: no adapter), and a caller.

/** A port: it declares an operation. */
trait Stamps { def now(): Long }

/** Implements the port and reads the clock itself: an adapter by its shape. */
final class SystemStamps extends Stamps { def now(): Long = System.currentTimeMillis() }

/** Declares nothing itself: the port is its parent's. */
trait InheritedStamps extends Stamps

/** Implements the port through the sub-interface, reads the clock itself: an adapter by its shape all the same. */
final class SystemInheritedStamps extends InheritedStamps { def now(): Long = System.currentTimeMillis() }

/** Declares only a lifecycle method: no port. */
trait Stoppable { def stop(): Unit }

/** Implements a lifecycle-only trait and reads the clock: no adapter. */
final class Stopper extends Stoppable { def stop(): Unit = println(System.currentTimeMillis()) }

/** Calls the port. */
final class Uses(stamps: Stamps) { def at: Long = stamps.now() }
