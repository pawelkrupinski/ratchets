package ratchets.bytecode

import ratchets.TestRules
import org.scalatest.matchers.should.Matchers
import org.scalatest.wordspec.AnyWordSpec

/** What makes a class a collaborator of its own accord, read from a class file of the JDK. */
class CollaboratorsSpec extends AnyWordSpec with Matchers {

  private def read(name: String): ClassReferences.Compiled = {
    val stream = ClassLoader.getSystemResourceAsStream(name.replace('.', '/') + ".class")
    try ClassReferences.read(stream.readAllBytes())
    finally stream.close()
  }

  "a class holding an atomic" should {
    "be a collaborator for that state, with no infrastructure package named" in {
      val counter = read("java.util.concurrent.atomic.AtomicInteger")
      Collaborators.ownReason(counter, Map(counter.name -> counter), TestRules.knowledge) should be(
        Some("state: java.util.concurrent.atomic.AtomicInteger.value"))
    }
  }
}
