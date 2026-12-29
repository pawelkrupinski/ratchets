package ratchets.bytecode

import org.scalatest.matchers.should.Matchers
import org.scalatest.wordspec.AnyWordSpec

/** The controller seams of the exemption-slack measure (ControllerSeams), over a route interpreter's class file written by hand. */
class ControllerSeamsSpec extends AnyWordSpec with Matchers {

  private given CanEqual[ControllerSeams.Seam, ControllerSeams.Seam] = CanEqual.derived

  private val Interpreter = "p.Routes"
  private val NoAuth = "p.OpenRoutes"

  private def method(name: String, descriptor: String, isPrivate: Boolean = false) =
    ClassReferences.Method(name, descriptor, isPrivate, Set.empty, Set.empty)

  private val interpreter = ClassReferences.Compiled(
    Interpreter,
    Set.empty,
    ClassReferences.Shape.empty.copy(methods =
      Seq(
        method("<init>", "(Lp/Hidden;)V"),
        method("secure", "(Lp/Auth;Lp/Audit;)V"),
        method("secureAll", "(Lp/Auth;)V"),
        method("stream", "(Lp/Auth;Lp/Stream;)V"),
        method("upload", "(Lp/Auth;Lp/Upload;)V"),
        method("helper", "(Lp/Secret;)V", isPrivate = true),
        method("lambda$1", "(Lp/Lambda;)V"),
        method("open", "(Lp/OpenRoutes;Lp/Auth;)V")
      ))
  )

  private val seams = ControllerSeams.controllerSeams(Seq(interpreter), Interpreter, NoAuth)

  "the seams read from the route interpreter's class file" should {
    "be the interpreter, the no-auth interpreter and each class its public route methods take, sorted" in {
      seams.map(_.binary) shouldBe Seq(Interpreter, NoAuth, "p.Audit", "p.Auth", "p.Stream", "p.Upload")
    }

    "say why: the interpreter's, and the methods that take a class, the first three and a count of the rest" in {
      seams.head.why shouldBe "controller seam: the interpreter every route of a controller is built through"
      seams(1).why shouldBe "controller seam: the interpreter an unauthenticated controller's routes are built through"
      seams.find(_.binary == "p.Audit").get.why shouldBe
        "controller seam: Routes's secure take it; every route goes through them"
      seams.find(_.binary == "p.Auth").get.why shouldBe
        "controller seam: Routes's open, secure, secureAll and 2 more take it; every route goes through them"
    }

    "be refused when no class file of the interpreter was read" in {
      val refused = intercept[IllegalArgumentException](ControllerSeams.controllerSeams(Nil, Interpreter, NoAuth))
      refused.getMessage shouldBe "no class file of p.Routes was read"
    }
  }

  "the controller side" should {
    val names = Some(("p.Controller", Interpreter, NoAuth))
    def side(holds: (String, String) => Boolean, types: Seq[String] = Seq("p.Home", "p.Admin", "p.Plain")) =
      ControllerSeams.controllerSide(
        names,
        cls => if (cls == Interpreter) Seq(interpreter) else Nil,
        cls => if (cls == "p.Plain") Set.empty else Set("p.Controller"),
        types,
        holds)

    "count the controllers holding each seam in its preface, and name the interpreter it read" in {
      val answered = side((controller, seam) => seam == "p.Auth" || (seam == Interpreter && controller == "p.Home"))
      answered.isController("p.Home") shouldBe true
      answered.isController("p.Plain") shouldBe false
      answered.interpreter shouldBe Some(Interpreter)
      answered.seams shouldBe seams
      answered.preface shouldBe Seq(
        "Required controller seams (never cut), read from the class file of `p.Routes` " +
          "(the interpreter and what its public route methods take):",
        "- `p.Routes`: held by 1 of 2 controllers -- controller seam: the interpreter every route of a controller is built through",
        "- `p.Auth`: held by 2 of 2 controllers -- " + seams.find(_.binary == "p.Auth").get.why,
        "- a controller's endpoint contract: a collaborator handing out a data type those methods take " +
          "(tapir's `Endpoint`, behind `StreamingEndpoint`)"
      )
    }

    "be refused when no controller holds a seam: every seam verdict would be hollow" in {
      val refused = intercept[IllegalStateException](side((_, _) => false))
      refused.getMessage shouldBe "couplingExemptionSlack: no controller holds a seam of the route interpreter"
    }
  }

  "a class's required seams" should {
    val targetOf: String => Option[String] = {
      case "p.Auth"  => Some("p.AuthTarget")
      case Interpreter => Some("p.RoutesTarget")
      case _         => None
    }
    val withData = seams ++ Seq(ControllerSeams.Seam("scala.Function1", "logic"), ControllerSeams.Seam("java.util.List", "list"))

    "be the seams that map to a target, each with its reason" in {
      ControllerSeams.required(seams, targetOf) shouldBe Map(
        "p.AuthTarget" -> seams.find(_.binary == "p.Auth").get.why,
        "p.RoutesTarget" -> seams.head.why)
    }

    "add the endpoint contract of a target handing out a data type the route methods take, and never a library type" in {
      val handed = Set("p.Contracts", "p.Plain")
      val required = ControllerSeams.required(
        withData,
        targetOf,
        handed,
        (target, binary) => target == "p.Contracts" && Set("p.Stream", "scala.Function1", "java.util.List")(binary))
      required("p.Contracts") shouldBe
        "endpoint contract: hands out `Stream`, which the route methods take"
      required.keySet shouldBe Set("p.Contracts", "p.AuthTarget", "p.RoutesTarget")
    }

    "make no contract by default, whatever the route methods take" in {
      ControllerSeams.required(withData, targetOf, Set("p.Contracts")).keySet shouldBe Set("p.AuthTarget", "p.RoutesTarget")
    }

    "make no contract of a target handing out only library types" in {
      val required =
        ControllerSeams.required(withData, targetOf, Set("p.Contracts"), (_, binary) => binary.startsWith("scala."))
      required.keySet shouldBe Set("p.AuthTarget", "p.RoutesTarget")
    }
  }
}
