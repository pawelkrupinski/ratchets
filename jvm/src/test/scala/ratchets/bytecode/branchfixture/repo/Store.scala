package ratchets.bytecode.branchfixture.repo

import java.nio.file.{Files, Path}

// BranchChainSpec's ADAPTER (a source under a `repo` directory): a store read by `find` and by `count`.
trait Store {
  def find(id: String): Boolean
  def count(id: String): Int
}

final class FileStore(root: Path) extends Store {
  def find(id: String): Boolean = Files.exists(root.resolve(id))
  def count(id: String): Int = if (Files.exists(root.resolve(id))) 1 else 0
}
