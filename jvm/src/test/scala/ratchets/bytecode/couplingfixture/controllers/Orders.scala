package ratchets.bytecode.couplingfixture.controllers

// MeasureMainsSpec's controller case: Orders is a controller holding the route interpreter, the interpreter for open routes
// and the authentication its secured routes take; Idle holds nothing.

trait Controller

final class Auth
// interfaces nothing implements here: collaborators by that alone
final case class Stream(id: Int)
trait Routes { def secure(auth: Auth): Int; def stream(auth: Auth, stream: Stream): Int }
trait OpenRoutes { def size: Int }

// an interface nothing implements here, handing out the data type the route interpreter's methods take: the controller's endpoint contract
trait Contracts { def stream(): Stream }

final class Orders(routes: Routes, open: OpenRoutes, auth: Auth, contracts: Contracts) extends Controller {
  def list(): Int = routes.secure(auth) + open.size + contracts.stream().id
}

final class Idle { def nothing: Int = 0 }
