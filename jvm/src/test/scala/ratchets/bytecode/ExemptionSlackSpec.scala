package ratchets.bytecode

import ratchets.bytecode.Coupling.{Graph, Type}
import org.scalatest.matchers.should.Matchers
import org.scalatest.wordspec.AnyWordSpec

/** The slack in a fan-out exemption (project/ExemptionSlack.scala, `bin/coupling-report --exemption-slack`): which of a
  * class's collaborators its class files' methods show it could give up, over the fixture's compiled classes
  * (couplingfixture/slack/Asker.scala).
  */
class ExemptionSlackSpec extends AnyWordSpec with Matchers {

  private val pkg = "ratchets.bytecode.couplingfixture.slack"
  private lazy val compiled: Seq[ClassReferences.Compiled] = CouplingFixtures.compiled(pkg)
  private def in(name: String) = s"$pkg.$name"
  private val asker = in("Asker")
  private val targets =
    Set("Store", "Hashing", "Metrics", "Tally", "Corpus", "Fence", "Decoder", "Cursor", "Seed").map(in)
  // a binary name's top-level class, the target it counts as
  private def top(binary: String): Option[String] =
    Some(binary.takeWhile(_ != '$')).filter(n => n.startsWith(pkg + ".") && n != asker)
  private def classesOf(name: String) = compiled.filter(c => c.name == name || c.name.startsWith(name + "$"))
  // a planted class's subject: its targets, each fixture class it names mapped to itself, the given held fan-outs
  private def planted(
      cls: String,
      source: ExemptionSlack.Source,
      targets: Set[String],
      fanOuts: Map[String, Set[String]] = Map.empty): ExemptionSlack.Subject =
    ExemptionSlack.gather(
      cls,
      source,
      classesOf(cls),
      ExemptionSlack.Live(
        b => Some(b.takeWhile(_ != '$')).filter(targets),
        (provider, collaborator) =>
          ExemptionSlack.handsOut(
            classesOf(provider).filter(c => c.name == provider || c.name == provider + "$"),
            top,
            collaborator),
        (_, _) => false,
        fanOuts + (cls -> targets)),
      Nil
    )
  private lazy val slack = ExemptionSlack.of(planted(asker, ExemptionSlack.Exempted("class"), targets))
  private def use(name: String) = slack.uses.find(_.target == in(name)).get

  "a repository whose measure rules name no controller" should {
    "have no controller, no seam and no preface, its route interpreter never read" in {
      val side = ControllerSeams.controllerSide(
        None,
        cls => fail(s"read $cls's class files"),
        _ => Set(in("Fence")),
        Seq(asker),
        (_, _) => true)
      (side.isController(asker), side.seams, side.preface, side.interpreter) shouldBe ((false, Nil, Nil, None))
    }
  }

  "a controller type no class read extends" should {
    "be refused: every seam verdict would be hollow" in {
      val refused = intercept[IllegalStateException](
        ControllerSeams.controllerSide(
          Some((in("Fence"), asker, in("Store"))),
          classesOf,
          _ => Set.empty,
          Seq(asker),
          (_, _) => true))
      refused.getMessage should include(s"no subtype of ${in("Fence")} read")
    }
  }

  "a class's methods" should {
    "each be named as the source names them, a lambda's and a default argument's as the method holding it" in {
      ExemptionSlack.enclosing("a.X", "run$$anonfun$1") shouldBe "run"
      ExemptionSlack.enclosing("a.X", "run$$anonfun$1$$anonfun$2") shouldBe "run"
      ExemptionSlack.enclosing("a.X", "$anonfun$run$1") shouldBe "run"
      ExemptionSlack.enclosing("a.X", "$anonfun$1") shouldBe "a lambda"
      ExemptionSlack.enclosing("a.X", "$anonfun$adapted$2") shouldBe "a lambda"
      ExemptionSlack.enclosing("a.X", "run$default$2") shouldBe "run"
      ExemptionSlack.enclosing("a.X", "a$X$$run") shouldBe "run"
      ExemptionSlack.enclosing("a.X", "$lessinit$greater$default$1") shouldBe "<init>"
      ExemptionSlack.enclosing("a.X", "rows$lzyINIT1") shouldBe "rows"
      ExemptionSlack.enclosing("a.X", "run") shouldBe "run"
    }

    "be read per method from the class file, each with the classes it names" in {
      val ask = classesOf(asker).flatMap(_.shape.methods).find(_.name == "ask").get
      ask.uses should contain allOf (in("Metrics"), in("Corpus"), in("Cursor"))
      ask.uses should not contain in("Store")
    }
  }

  "a collaborator only forwarded into a constructor" should {
    "be a pass-through, and one only read while the class is built a builder" in {
      use("Decoder").passThrough shouldBe true
      use("Seed").passThrough shouldBe false
      use("Seed").buildsAnother shouldBe true
      use("Cursor").methods shouldBe Set("ask")
      Seq("Cursor", "Store", "Metrics").map(use).exists(u => u.passThrough || u.buildsAnother) shouldBe false
    }
  }

  "a class that forwards into classes that are no collaborators" should {
    "be folded away with no product for its holders to build" in {
      val host = in("Host")
      val relay = ExemptionSlack.of(
        planted(in("Forwarder"), ExemptionSlack.Frozen, Set(in("Store"), in("Decoder")), Map(host -> Set(in("Forwarder"), in("Store")))))
      relay.uses.map(u => (u.passThrough, u.builtHere)) shouldBe Seq((true, false), (true, false))
      relay.fold.map(_.description) shouldBe Some("fold the class away: it only forwards")
      relay.fold.map(_.elsewhere) shouldBe Some(Seq(host -> -1))
    }
  }

  "the controller seams a class is gathered with" should {
    "be required of the collaborators they map to, and a class the graph holds nothing for has no targets" in {
      val seam = ControllerSeams.Seam(in("Store"), "controller seam: every route goes through it")
      val live = ExemptionSlack.Live(b => Some(b.takeWhile(_ != '$')).filter(_ == in("Store")), (_, _) => false, (_, _) => false, Map.empty)
      val subject = ExemptionSlack.gather(asker, ExemptionSlack.Frozen, classesOf(asker), live, Seq(seam))
      subject.targets shouldBe empty
      subject.required shouldBe Map(in("Store") -> "controller seam: every route goes through it")
    }
  }

  "two groups of collaborators each used by the same methods" should {
    "be listed in the order of their first member" in {
      val twins = ExemptionSlack.of(
        planted(in("Twins"), ExemptionSlack.Frozen, Set(in("Store"), in("Hashing"), in("Metrics"), in("Tally"))))
      twins.coUsed shouldBe Seq(Seq(in("Hashing"), in("Store")), Seq(in("Metrics"), in("Tally")))
    }
  }

  "a collaborator the class constructs and uses no further" should {
    "be built here, no cut, while what it was handed for it is a pass-through" in {
      val built = ExemptionSlack.of(planted(in("Wiring"), ExemptionSlack.Frozen, Set(in("Store"), in("Router"))))
      val router = built.uses.find(_.target == in("Router")).get
      (router.builtHere, router.buildsAnother, router.passThrough) shouldBe ((true, false, false))
      built.uses.find(_.target == in("Store")).get.passThrough shouldBe true
      // all it does is that forwarding: the cut is the fold (below), not injecting the router
      (built.fanOut, built.folds, built.after) shouldBe ((2, true, 0))
    }
  }

  "collaborators used by exactly the same methods" should {
    "be one co-used group, not suggested when only a new class could hold it: the summed fan-out would rise" in {
      use("Store").methods shouldBe Set("file", "count")
      slack.coUsed shouldBe Seq(Seq(in("Hashing"), in("Store")))
      val group = slack.cuts.find(_.description.contains("one new collaborator")).get
      (group.removed, group.sum, group.falls) shouldBe ((Set(in("Store")), 1, false))
      slack.suggested should not contain group
      slack.withheld should contain(group)
    }

    "be suggested as a move into the member already holding the rest: the sum falls" in {
      val ledger = ExemptionSlack.of(
        planted(
          in("Ledger"),
          ExemptionSlack.Frozen,
          Set(in("Store"), in("Journal")),
          Map(in("Journal") -> Set(in("Store")))))
      ledger.coUsed shouldBe Seq(Seq(in("Journal"), in("Store")))
      ledger.suggested.map(c => (c.description, c.removed, c.sum)) shouldBe
        Seq(("move balance, post into `Journal`, which already holds `Store`", Set(in("Store")), -1))
      ledger.after shouldBe 1
    }

    "leave out the class's own state: wrapping it with another into a helper is no cut" in {
      val watcher = ExemptionSlack.of(planted(in("Watcher"), ExemptionSlack.Frozen, Set(in("Store"), in("Tally"))))
      val tally = watcher.uses.find(_.target == in("Tally")).get
      (tally.methods, tally.parameter, tally.constructed, tally.ownState) shouldBe
        ((Set("file", "count"), false, true, true))
      watcher.coUsed shouldBe empty
      watcher.suggested shouldBe empty
      watcher.after shouldBe 2
    }
  }

  "a class that only forwards" should {
    "be folded away, its holder building what it built" in {
      val forwarder = in("Forwarder")
      val holder = in("Host")
      val folded = ExemptionSlack.of(
        planted(
          forwarder,
          ExemptionSlack.Frozen,
          Set(in("Store"), in("Decoder"), in("Router"), in("Cursor")),
          Map(holder -> Set(forwarder, in("Store"), in("Decoder")))))
      folded.uses.filter(_.passThrough).map(_.target) shouldBe Seq(in("Decoder"), in("Store"))
      folded.uses.filter(_.builtHere).map(_.target) shouldBe Seq(in("Cursor"), in("Router"))
      folded.folds shouldBe true
      // the holder loses the forwarder and gains the router and the cursor: +1; the forwarder's 4 go
      folded.suggested.map(c => (c.removed.size, c.elsewhere, c.sum)) shouldBe Seq((4, Seq(holder -> 1), -3))
      (folded.after, folded.sum) shouldBe ((0, -3))
    }

    "not be folded when a method of its own uses a collaborator" in {
      slack.folds shouldBe false
      slack.fold shouldBe None
    }
  }

  "a collaborator used only beside another" should {
    "be reached through it when that one hands it out, else only a hint" in {
      slack.through shouldBe Seq(in("Fence") -> in("Corpus"))
      // the tally only where the metrics are, not handed out; the cursor, only where the corpus is, is the asker's own
      // state (it builds and keeps it), so it is neither cut nor hinted
      slack.beside shouldBe Seq(in("Tally") -> in("Metrics"))
      use("Cursor").ownState shouldBe true
    }
  }

  "the estimate" should {
    "take out the pass-through, the builder and the reached-through, each cut's sum falling" in {
      slack.fanOut shouldBe 9
      slack.after shouldBe 6
      slack.suggested.foreach(_.falls shouldBe true)
      slack.sum shouldBe -3
    }
  }

  "a class whose class files were not read" should {
    "be refused, not read as having no slack" in {
      (the[IllegalArgumentException] thrownBy ExemptionSlack.of(ExemptionSlack
        .Subject(asker, ExemptionSlack.Exempted("class"), targets, Nil, Map.empty))).getMessage should include(
        s"no class file of $asker was read")
    }
  }

  "the classes read" should {
    "be each fan-out exemption naming one class and each frozen fan-out row, patterns and distance rows left out" in {
      val graph =
        Graph(Seq("a.Root", "a.Frozen", "a.Both", "a.Other").map(Type(_, "api", isAbstract = false)), Set.empty)
      val exemptions = Exemptions(
        Seq(
          Exemption("root", "a.Root", "exempt", "core", "the root"),
          Exemption("root", "b.*", "exempt", "core", "every b"),
          Exemption("class", "a.Both", "12", "core", "both"),
          Exemption("foundation", "a", "exempt", "core", "a package")
        ))
      ExemptionSlack.subjects(
        graph,
        exemptions,
        Seq("limit\tfanout\t9", "fanout\ta.Frozen\t12", "fanout\ta.Both\t12")) shouldBe
        Seq(
          "a.Root" -> ExemptionSlack.Exempted("root"),
          "a.Both" -> ExemptionSlack.Exempted("class"),
          "a.Frozen" -> ExemptionSlack.Frozen)
    }
  }

  "the report" should {
    "name each collaborator's flags and the cut, and call an exemption within the limit after it stale" in {
      val report = ExemptionSlack.report(Seq(slack), _ => "state")
      report should include(
        s"## `$asker`, exemption (class): 9 -> 6, sum -3 (within the limit: the exemption may be stale)")
      report should include(s"- `${in("Decoder")}` (state): no method -- **pass-through**")
      report should include("**reached through** `Corpus`")
      report should include("ask `Corpus` for what `Fence` answers (class -1: sum -1)")
      report should include(
        "Not suggested (the summed fan-out does not fall): one new collaborator holding `Hashing`, `Store` " +
          "(class -1, a new holder +2: sum +1).")
      report should include(
        "1 classes read (1 exemptions, 0 frozen rows); 1 would come within the limit (9): `Asker` 9 -> 6, sum -3.")
      ExemptionSlack.report(Seq(slack.copy(source = ExemptionSlack.Frozen)), _ => "state") should
        include("9 -> 6, sum -3 (within the limit: a candidate cut)")
    }

    "refuse an empty list: nothing was measured" in {
      an[IllegalArgumentException] should be thrownBy ExemptionSlack.report(Nil, _ => "")
    }
  }
}
