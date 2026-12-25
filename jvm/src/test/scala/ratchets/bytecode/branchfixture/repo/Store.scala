package ratchets.bytecode.branchfixture.repo

import java.nio.file.{Files, Path}

// BranchChainSpec's ADAPTER (a source under a `repo` directory): a store read by `find`.
trait Store {
  def find(id: String): Boolean
}

final class FileStore(root: Path) extends Store {
  def find(id: String): Boolean = Files.exists(root.resolve(id))
}
