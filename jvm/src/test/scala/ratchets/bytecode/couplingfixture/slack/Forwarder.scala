package ratchets.bytecode.couplingfixture.slack

// ExemptionSlackSpec's planted cases beside Asker's.

// Forwarder only forwards: what it is handed goes into the router and the cursor it builds, and it keeps only what they
// answer -- the cut is to fold it away (its holder builds the two itself).
final class Forwarder(store: Store, decoder: Decoder) {
  val routes: Int = new Router(store).size
  val cursor: Cursor = new Cursor(decoder)
}

// Watcher builds its own tally (state it keeps) and uses it in every method that uses the store: a co-used pair once,
// but wrapping its own state into a helper with the store would move it, not cut it.
final class Watcher(store: Store) {
  private val seen = new Tally
  def file(x: Int): Unit = { store.put(x); seen.bump() }
  def count: Int = store.count + seen.bump()
}

// Ledger's two methods each use the store and the journal, and the journal already holds the store: the methods could
// move into the journal, and nothing new is needed to hold the pair.
final class Ledger(store: Store, journal: Journal) {
  def post(x: Int): Int = { store.put(x); journal.write(x) }
  def balance: Int = store.count + journal.write(0)
}
final class Journal(store: Store) { private var n = 0; def write(x: Int): Int = { n += 1; store.count + x + n } }

// Twins' methods pair its collaborators: the store with the hashing, the metrics with the tally -- two co-used groups.
final class Twins(store: Store, hashing: Hashing, metrics: Metrics, tally: Tally) {
  def keep(x: Int): Int = store.count + hashing.of(x)
  def file(x: Int): Unit = store.put(hashing.of(x))
  def measure(): Int = metrics.asked() + tally.bump()
  def recount(): Int = tally.bump() + metrics.asked()
}
