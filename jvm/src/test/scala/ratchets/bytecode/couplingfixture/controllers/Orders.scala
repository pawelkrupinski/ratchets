package ratchets.bytecode.couplingfixture.controllers

// MeasureMainsSpec's controller case: Orders is a controller holding the route interpreter, the interpreter for open routes
// and the authentication its secured routes take; Idle holds nothing.

trait Controller

final class Auth
// interfaces nothing implements here: collaborators by that alone
trait Routes { def secure(auth: Auth): Int }
trait OpenRoutes { def size: Int }

final class Orders(routes: Routes, open: OpenRoutes, auth: Auth) extends Controller {
  def list(): Int = routes.secure(auth) + open.size
}

final class Idle { def nothing: Int = 0 }
