package ratchets.quality

import java.time.Instant

/** The pass-through kinds' fixture (PassThroughsTest): compiled with the quality tests, its TASTy read by PassThroughs. Each
  * chain's head is the line its test names; the measure reads the main classes, not these.
  */
object PassThroughShapes {
  final case class Trace(id: String)
  final case class Settings(retries: Int)

  // a context value through two methods that never read it: a context hit at its head
  def handle(order: Int)(using trace: Trace): Int = validate(order + 1)
  def validate(order: Int)(using trace: Trace): Int = store(order * 2)
  def store(order: Int)(using trace: Trace): Int = trace.id.length + order

  // a clock value through four working methods: a context hit, and not a chain hit as well
  def due(now: Instant, days: Int): Boolean = dueBy(now, days + 1)
  def dueBy(now: Instant, days: Int): Boolean = dueIn(now, days - 1)
  def dueIn(now: Instant, days: Int): Boolean = if (days > 0) dueAt(now, days) else false
  def dueAt(now: Instant, days: Int): Boolean = late(now, days * 2)
  def late(now: Instant, days: Int): Boolean = now.isAfter(Instant.EPOCH.plusSeconds(days.toLong))

  // a value through four methods each doing work of its own: a chain hit at its head
  def page(url: String, tries: Int): Int = fetch(url, tries + 1)
  def fetch(url: String, tries: Int): Int = retry(url, tries - 1)
  def retry(url: String, tries: Int): Int = if (tries > 0) attempt(url, tries) else 0
  def attempt(url: String, tries: Int): Int = read(url, tries * 2)
  def read(url: String, tries: Int): Int = url.length + tries

  // the same through three methods: under the chain limit
  def short(key: String, count: Int): Int = shorter(key, count + 1)
  def shorter(key: String, count: Int): Int = shortest(key, count - 1)
  def shortest(key: String, count: Int): Int = ended(key, count * 2)
  def ended(key: String, count: Int): Int = key.length + count

  // thin wrappers, each one call handing its parameters on: no frame of it counts
  def open(path: String, mode: Int): Int = openIn(path, mode)
  def openIn(path: String, mode: Int): Int = openAt(path, mode)
  def openAt(path: String, mode: Int): Int = openNow(path, mode)
  def openNow(path: String, mode: Int): Int = opened(path, mode)
  def opened(path: String, mode: Int): Int = path.length + mode

  // the operation's own subject, the one parameter each method works on: no frame of it counts
  def parse(text: String): Int = parseLines(text) + 1
  def parseLines(text: String): Int = parseLine(text) + 2
  def parseLine(text: String): Int = parseWord(text) + 3
  def parseWord(text: String): Int = parsed(text) + 4
  def parsed(text: String): Int = text.length

  // two methods handing a value back and forth: the way down ends where it would come round again, under the chain limit
  def serve(key: String, round: Int): Int = ping(key, round * 2)
  def ping(key: String, round: Int): Int = if (round > 0) pong(key, round - 1) else pong(key, 0)
  def pong(key: String, round: Int): Int = ping(key, round + 1)

  // two anonymous classes of one scope, each with a method of the same signature: two methods, not one
  trait Helper { def helper(text: String): Int }
  val firstAnonymous: Helper = new Helper { def helper(text: String): Int = text.length }
  val secondAnonymous: Helper = new Helper { def helper(text: String): Int = text.length + 1 }

  // a type passed on by more methods than read it: a type finding where its score reaches the limit, else a chain hit
  def run(settings: Settings, step: Int): Int = runStep(settings, step + 1)
  def runStep(settings: Settings, step: Int): Int = runOnce(settings, step - 1)
  def runOnce(settings: Settings, step: Int): Int = if (step > 0) runLast(settings, step) else 0
  def runLast(settings: Settings, step: Int): Int = ran(settings, step * 2)
  def ran(settings: Settings, step: Int): Int = settings.retries + step
}
