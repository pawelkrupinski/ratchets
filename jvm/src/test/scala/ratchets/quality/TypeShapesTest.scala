package ratchets.quality

import org.scalatest.matchers.should.Matchers
import org.scalatest.wordspec.AnyWordSpec

/** Whether a type written as text is a collaborator or data (TypeShapes), the reading behind the `collaborators` parameters rule. */
class TypeShapesTest extends AnyWordSpec with Matchers {

  private val data = Set("Money", "Row")

  private def collaborator(text: String): Boolean = TypeShapes.isCollaborator(text, data ++ TypeShapes.StandardValues)

  "a named type" should {
    "be a collaborator unless it is a standard value or a known data type, qualified or not" in {
      collaborator("Repository") shouldBe true
      collaborator("String") shouldBe false
      collaborator("Money") shouldBe false
      collaborator("java.time.Instant") shouldBe false
      collaborator("shop.Repository") shouldBe true
    }

    "be a collaborator through a container only when every argument is, and by its own name past a type constructor" in {
      collaborator("Option[Repository]") shouldBe true
      collaborator("Option[Money]") shouldBe false
      collaborator("Map[String, Repository]") shouldBe false
      collaborator("Either[Repository, Clock]") shouldBe true
      collaborator("Map[Repository, Clock]") shouldBe true
      collaborator("Page[Money]") shouldBe true
      collaborator("Row[Repository]") shouldBe false
    }
  }

  "a function, a tuple, a compound and a refinement" should {
    "read a function as a collaborator, however it is wrapped in brackets" in {
      collaborator("Int => String") shouldBe true
      collaborator("(Int, Int) => Int") shouldBe true
      collaborator("Option[Int => Int]") shouldBe true
    }

    "read a tuple, a bare refinement and the empty text as data" in {
      collaborator("(Int, String)") shouldBe false
      collaborator("(Repository, Clock)") shouldBe false
      collaborator("{ def run: Int }") shouldBe false
      collaborator("") shouldBe false
    }

    "read a compound as data only when every member is, and a refinement by its base" in {
      collaborator("Money & Row") shouldBe false
      collaborator("Money | Repository") shouldBe true
      collaborator("Money with Repository") shouldBe true
      collaborator("Repository { def run: Int }") shouldBe true
      collaborator("Money { def run: Int }") shouldBe false
      collaborator("Option[Money & Row]") shouldBe false
    }
  }

  "an opaque alias" should {
    "be data when its body is a standard value or a known data type, and a collaborator otherwise" in {
      TypeShapes.isDataAlias("String", Set.empty) shouldBe true
      TypeShapes.isDataAlias("Money", Set("Money")) shouldBe true
      TypeShapes.isDataAlias("Repository", Set("Money")) shouldBe false
      TypeShapes.isDataAlias("Int => Int", Set.empty) shouldBe false
    }
  }
}
