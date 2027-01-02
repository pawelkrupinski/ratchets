package com.github.benmanes.caffeine.cache

/** A stand-in for the cache library's type, by its name alone: the library does not depend on it, and MutableStatesTest's
  * fixture needs a cache an object only reads through `get`.
  */
trait Cache[K, V] {
  def get(key: K, compute: K => V): V
}
