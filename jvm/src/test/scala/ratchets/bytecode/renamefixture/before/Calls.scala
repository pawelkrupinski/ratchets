package ratchets.bytecode.renamefixture.before

import ratchets.bytecode.renamefixture.before.repo.Store

// RenamedChainSpec: the caller reads the store, and calls a service that writes it and reads it back -- two reads of
// `find` on one chain. `before` and `after` differ only in the service class's name.
final class Caller(store: Store, service: Service) {
  def run(id: String): Unit = {
    service.process(id)
    if (store.find(id)) ()
  }
}

final class Service(store: Store) {
  def process(id: String): Unit = {
    written(id)
    readBack(id)
  }
  def written(id: String): Unit = store.save(id)
  def readBack(id: String): Boolean = store.find(id)
}
