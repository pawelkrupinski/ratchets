package ratchets.quality

import com.typesafe.scalalogging.{LazyLogging, Logger, StrictLogging}
import org.slf4j.Marker

/** The log-interpolated-throwable rule's fixture (LogThrowablesTest): compiled with the quality tests, its TASTy read by
  * LogThrowables. Every line marked `// hit` must be flagged, and no other line. The measure reads the main classes, not
  * these.
  */
object LogThrowableShapes {

  final class BrokenInput(message: String) extends RuntimeException(message)

  sealed trait Failure extends Throwable
  final case class Timeout(seconds: Int) extends RuntimeException with Failure

  /** A method named like a log level on a type that is no scala-logging Logger. */
  final class Console {
    def error(message: String): Unit = ()
    def warn(message: String): Unit = ()
  }

  final class Lazy extends LazyLogging {
    def interpolates(e: Exception): Unit = logger.warn(s"lazy: $e") // hit
  }

  final class Strict extends StrictLogging {
    def interpolates(e: Throwable): Unit = logger.info(s"strict: $e") // hit
  }

  /** An inline method hands its caller's message back inside an Inlined tree. */
  transparent inline def same(inline message: String): String = message

  def hits(logger: Logger, marker: Marker, e: Throwable, broken: BrokenInput, failure: Failure, timeout: Timeout, n: Int): Unit = {
    logger.error(s"x: $e") // hit
    logger.error(s"x: $broken") // hit
    logger.error(s"x: $failure") // hit
    logger.error(s"x: $timeout and $n") // hit
    logger.warn(s"x: $n then $e") // hit
    logger.info(raw"x: $e") // hit
    logger.debug(f"x: $e%s") // hit
    logger.trace(s"x: ${e}") // hit
    logger.error((s"x: $e": String)) // hit
    logger.error(same(s"x: $e")) // hit
    logger.error(marker, s"x: $e") // hit
    logger.error( // hit
      s"""x: $e""")
    val either: Either[Throwable, Int] = Left(e)
    either.left.foreach(left => logger.error(s"x: $left")) // hit
  }

  def notHits(logger: Logger, marker: Marker, console: Console, e: Throwable, n: Int, text: String): Unit = {
    logger.error(s"x: ${e.getMessage}")
    logger.error("x", e)
    logger.error(s"x: $n", e)
    logger.error(s"x: $n")
    logger.error(s"x: $e", n) // the macro keeps the message of a call with arguments as it is
    logger.error(marker, s"x: $n")
    logger.error(marker, s"x: $n", e)
    logger.error(s"x: $text")
    logger.error("x: {}", n)
    logger.error(e.toString)
    logger.error(s"x: ${e.getClass.getName}")
    console.error(s"x: $e")
    console.warn(s"x: $e")
    println(s"x: $e")
    val message = s"x: $e"
    logger.error(message)
  }
}
