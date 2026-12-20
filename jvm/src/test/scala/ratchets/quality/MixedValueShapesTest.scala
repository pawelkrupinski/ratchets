package ratchets.quality

import org.scalatest.flatspec.AnyFlatSpec
import org.scalatest.matchers.should.Matchers

/** The shapes the `mixed` measure reads as no decision interleaved with IO (Paweł, 2026-12-19, "fix the measure", lane
  * mx-m7): each rule's must-match case is a method of core's Vendor code (reduced), and beside it the same shape
  * where a decision DOES interleave with IO, which keeps counting. The expected numbers are the method's counted
  * decisions at `threshold = 1`; the comment on a method says what the old measure counted.
  */
class MixedValueShapesTest extends AnyFlatSpec with Matchers {

  private val path = "api/src/main/scala/a/Shapes.scala"
  private val source =
    """package a
      |
      |final class Shapes(repo: Repo, turns: Turns, alerts: Alerts, notice: Notice, wallets: Wallets) {
      |  def trigger(asset: Asset, pass: Pass): Step = pass.trigger match {
      |    case Trigger.Scheduled => daily(asset, pass) // trigger
      |    case Trigger.Manual    => now(asset, pass) // trigger
      |    case Trigger.Arrival   => arrival(asset, pass) // trigger
      |  }
      |  def triggerRead(asset: Asset, pass: Pass): Step = pass.current match { // triggerRead
      |    case Trigger.Scheduled => daily(asset, pass)
      |    case Trigger.Manual    => now(asset, pass)
      |    case Trigger.Arrival   => arrival(asset, pass)
      |  }
      |  def triggerOption(asset: Asset, pass: Pass): Step = pass.found match {
      |    case Some(1) => daily(asset, pass) // triggerOption
      |    case Some(n) => now(asset, pass)
      |    case None    => arrival(asset, pass)
      |  }
      |  def onceTaken(order: Order, claim: Either[Err, Claim]): Outcome = claim match {
      |    case Left(error)                  => Unavailable(error)
      |    case Right(Claim.Waiting(holder)) => Waiting(holder)
      |    case Right(Claim.Recorded)        => Recorded(recordedTurn(order)) // onceTaken
      |    case Right(Claim.Taken(turn))     => send(turn) // onceTaken
      |  }
      |  def onceLibrary(order: Order, claim: Either[Err, Option[Claim]]): Outcome = claim match {
      |    case Left(error)         => Unavailable(error)
      |    case Right(Some(claim)) => send(claim) // onceLibrary
      |    case Right(None)        => Recorded(recordedTurn(order)) // onceLibrary
      |  }
      |  def held(limits: Limits, label: String): Option[Step] =
      |    turns.inFlight() match { // held
      |      case Left(error) => Some(alerts.report(error)) // held
      |      case Right(found) =>
      |        found.find(turn => limits.rebalancedBy(turn) && Ids.isArrival(turn.id)).map(waits)
      |    }
      |  def heldByRead(limits: Limits, label: String): Option[Step] =
      |    turns.inFlight() match { // heldByRead
      |      case Left(error) => Some(alerts.report(error)) // heldByRead
      |      case Right(found) =>
      |        found.find(turn => repo.known(turn) && Ids.isArrival(turn.id)).map(waits) // heldByRead
      |    }
      |  def heldComparing(limits: Limits, label: String): Option[Step] =
      |    turns.inFlight() match { // heldComparing
      |      case Left(error) => Some(alerts.report(error)) // heldComparing
      |      case Right(found) =>
      |        found.find(turn => limits.rebalancedBy(turn) && (turn.age > limits.age)).map(waits)
      |    }
      |  def incoming(network: Net, address: String): Result[Boolean] =
      |    for {
      |      issued <- addresses.isIssued(network, address) // incoming
      |      inPool <- pool.reservedBy(network, address).map(_ != Missing) // incoming
      |      orders <- repo.orders(network, address) // incoming
      |    } yield issued || inPool || orders.nonEmpty
      |  def incomingRead(network: Net, address: String): Result[Boolean] =
      |    for {
      |      issued <- addresses.isIssued(network, address) // incomingRead
      |      inPool <- pool.reservedBy(network, address).map(_ != Missing) // incomingRead
      |    } yield issued || inPool || repo.known(address) // incomingRead
      |  def incomingChecked(network: Net, address: String): Result[Boolean] = {
      |    val issued = addresses.isIssued(network, address) // incomingChecked
      |    if (issued || pool.has(address) || repo.has(network)) alerts.found(address) // incomingChecked
      |    Right(issued)
      |  }
      |  def followUp(found: Found): Unit = {
      |    val outcomes = found.stragglers.map(follow) // followUp
      |    val resolved = outcomes.count { case _: Resolved => true; case _ => false }
      |    val couldNot = outcomes.count { case _: CouldNot => true; case _ => false }
      |    alerts.announce(resolved, couldNot) // followUp
      |  }
      |  def followUpComputing(found: Found): Unit = {
      |    val outcomes = found.stragglers.map(follow) // followUpComputing
      |    val resolved = outcomes.count { case r: Resolved => r.done; case _ => false }
      |    val couldNot = outcomes.count { case r: CouldNot if r.retry => true; case _ => false }
      |    alerts.announce(resolved, couldNot) // followUpComputing
      |  }
      |  def followUpActing(found: Found): Unit = {
      |    val outcomes = found.stragglers.map(follow) // followUpActing
      |    val resolved = outcomes.count {
      |      case _: Resolved =>
      |        repo.mark() // followUpActing
      |        true
      |      case _ => false
      |    }
      |    val kept = outcomes.count { case _: Resolved => true; case _ => true }
      |    alerts.announce(resolved, kept) // followUpActing
      |  }
      |  def onTransaction(event: Event): Unit =
      |    for {
      |      network <- Credits.confirmedOn(event)
      |      hot <- wallets.hotWallet(network)
      |      if Credits.credits(event, hot)
      |    } notice.credited(network) // onTransaction
      |  def onForeign(event: Event): Unit =
      |    for {
      |      network <- Other.confirmedOn(event)
      |      hot <- wallets.hotWallet(network)
      |      if Credits.credits(event, hot)
      |    } notice.credited(network) // onForeign
      |  def onCollected(event: Event): Unit =
      |    for {
      |      network <- networks(event)
      |      if Credits.credits(event, network)
      |    } notice.credited(network) // onCollected
      |  def networks(event: Event): List[Net] = event.networks
      |  def store(event: Event, kind: String): Either[String, Row] =
      |    repo.upsert(row).left.map(error => s"could not record: $error").map { _ => // store
      |      val stored = repo.get(event.id).toOption.flatten.getOrElse(row) // store
      |      if (Recorder.confirmsSweep(kind, event))
      |        event.blockchain.flatMap(_.network).foreach(onConfirmed) // storeConfirm
      |      if (Recorder.finishesSweep(kind, stored))
      |        sweepLog.finished(stored, wallet(stored.sourceId).toOption.flatten) // storeFinished
      |      stored
      |    }
      |  def storeComputing(event: Event, kind: String): Either[String, Row] =
      |    repo.upsert(row).left.map(error => s"could not record: $error").map { _ => // storeComputing
      |      val stored = repo.get(event.id).toOption.flatten.getOrElse(row) // storeComputing
      |      if (Recorder.confirmsSweep(kind, event))
      |        event.blockchain.flatMap(chain => chain.network.map(_ + 1)).foreach(onConfirmed) // computingConfirm
      |      if (Recorder.finishesSweep(kind, stored))
      |        sweepLog.finished(stored, wallet(stored.sourceId).toOption.flatten) // computingFinished
      |      stored
      |    }
      |}
      |
      |object Credits {
      |  def confirmedOn(event: Event): Option[Net] = event.network
      |  def credits(event: Event, hot: Hot): Boolean = event.destination == hot.id
      |}
      |""".stripMargin

  private def marked(name: String): Seq[Int] =
    source.linesIterator.zipWithIndex.collect { case (line, index) if line.endsWith(s"// $name") => index + 1 }.toSeq

  /** One effect site on each line marked `// <method>`, called as the line's last receiver names it. */
  private def sitesOf(name: String, called: String): Seq[MixedMethods.Site] =
    marked(name).map(line => MixedMethods.Site(path, line, "a.Shapes#m", s"a.$called -> java.time.Clock#instant"))

  private val sites: Seq[MixedMethods.Site] = Seq(
    sitesOf("trigger", "Shapes#daily"),
    sitesOf("triggerRead", "Pass#current"),
    sitesOf("triggerOption", "Shapes#daily"),
    sitesOf("onceTaken", "Shapes#send"),
    sitesOf("onceLibrary", "Shapes#send"),
    sitesOf("held", "Turns#inFlight"),
    sitesOf("heldByRead", "Repo#known"),
    sitesOf("heldComparing", "Turns#inFlight"),
    sitesOf("incoming", "Addresses#isIssued"),
    sitesOf("incomingRead", "Repo#known"),
    sitesOf("incomingChecked", "Alerts#found"),
    sitesOf("followUp", "Alerts#announce"),
    sitesOf("followUpComputing", "Alerts#announce"),
    sitesOf("followUpActing", "Repo#mark"),
    sitesOf("onTransaction", "Notice#credited"),
    sitesOf("onForeign", "Notice#credited"),
    sitesOf("onCollected", "Notice#credited"),
    sitesOf("store", "Repo#upsert"),
    sitesOf("storeConfirm", "Shapes#onConfirmed"),
    sitesOf("storeFinished", "SweepLog#finished") ++ sitesOf("storeFinished", "Wallets#find"),
    sitesOf("storeComputing", "Repo#upsert"),
    sitesOf("computingConfirm", "Shapes#onConfirmed"),
    sitesOf("computingFinished", "SweepLog#finished") ++ sitesOf("computingFinished", "Wallets#find")
  ).flatten

  /** Each method's counted decisions (the row's value at threshold 1; absent when it holds no site). */
  private lazy val decisions: Map[String, Int] =
    MixedMethods
      .of(QualityReport.measure(Seq(QualityReport.SourceFile(path, source))), sites, threshold = 1)
      .map(m => m.key.stripPrefix(s"$path:Shapes.") -> m.decisions)
      .toMap

  "a match on a member of a parameter" should "dispatch when its cases are the user's enum cases (AssetRebalance.rebalance: 4 before, 1 now)" in {
    decisions("trigger") shouldBe 1
  }

  it should "count in full when the member performs IO, or when its cases are the library's Option" in {
    decisions("triggerRead") shouldBe 4
    decisions("triggerOption") shouldBe 4
  }

  "a match on a parameter's Either of the user's cases" should "dispatch (TreasuryTransfer.onceTaken: 5 before, 1 now)" in {
    decisions("onceTaken") shouldBe 1
  }

  it should "count in full when the Right holds a library type (an Option is a decision of its own)" in {
    decisions("onceLibrary") shouldBe 4
  }

  "a boolean chain in a lambda or a yield" should "leave the count when it only combines values (heldByArrival 3 -> 2, isIncoming 3 -> 1)" in {
    decisions("held") shouldBe 2
    decisions("incoming") shouldBe 1
  }

  it should "count in full when an operand performs IO on its lines, computes, or steers an `if`" in {
    decisions("heldByRead") shouldBe 3
    decisions("heldComparing") shouldBe 3
    decisions("incomingRead") shouldBe 3
    decisions("incomingChecked") shouldBe 4
  }

  "a type-test partial function" should "be no decision (VendorOutgoingFollowUp.followUp: 3 before, 1 now)" in {
    decisions("followUp") shouldBe 1
  }

  it should "count in full when an arm computes or acts, a guard narrows it, or both arms answer alike" in {
    decisions("followUpComputing") shouldBe 4
    decisions("followUpActing") shouldBe 3
  }

  "a for ... do over a proven Option" should "be no loop; its guard still counts (VendorHotWalletCredits.onTransaction: 3 before, 2 now)" in {
    decisions("onTransaction") shouldBe 2
  }

  it should "stay a loop over a call into another file or over a def not declared Option" in {
    decisions("onForeign") shouldBe 3
    decisions("onCollected") shouldBe 3
  }

  "an if on a pure predicate whose arm selects a member in a lambda" should "dispatch (VendorOutgoingRecorder.storeOutgoing: 3 before, 2 now)" in {
    decisions("store") shouldBe 2
  }

  it should "count in full when the lambda computes" in {
    decisions("storeComputing") shouldBe 3
  }
}
