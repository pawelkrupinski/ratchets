package ratchets.bytecode.renamefixture.before.repo

import java.nio.file.{Files, Path}

// RenamedChainSpec's ADAPTER (a source under a `repo` directory): a store read by `find`, written by `save`.
trait Store {
  def find(id: String): Boolean
  def save(id: String): Unit
}

final class FileStore(root: Path) extends Store {
  def find(id: String): Boolean = Files.exists(root.resolve(id))
  def save(id: String): Unit = Files.writeString(root.resolve(id), id)
}
