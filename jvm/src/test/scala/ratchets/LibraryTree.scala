package ratchets

import java.nio.file.{Files, Path, Paths}

/** Where the library's own test sources are on disk, from whichever directory the tests run in: the library's checkout
  * root, or a consumer's, which holds the library as `vendor/ratchets`. Some specs read a fixture's source text, or the
  * path a compiled fixture's TASTy records.
  */
object LibraryTree {

  private val Vendored = Paths.get("vendor", "ratchets")

  /** The directory above the working directory that holds `relative` (a path inside the library, `jvm/src/...`), and
    * the path of that file from it: `relative` itself in the library, `vendor/ratchets/<relative>` in a consumer.
    */
  def locate(relative: String): (Path, Path) = {
    val candidates = Seq(Paths.get(relative), Vendored.resolve(relative))
    val found = Iterator
      .iterate(Paths.get("").toAbsolutePath)(_.getParent)
      .takeWhile(_ != null)
      .flatMap(directory => candidates.find(c => Files.exists(directory.resolve(c))).map(directory -> _))
      .nextOption()
    found.getOrElse(throw new IllegalStateException(s"no $relative above ${Paths.get("").toAbsolutePath}"))
  }

  /** The file `relative` (a path inside the library). */
  def file(relative: String): Path = {
    val (root, path) = locate(relative)
    root.resolve(path)
  }
}
