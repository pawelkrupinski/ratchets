package ratchets.quality

/** Scala sources for the clone measure's tests: methods long enough that a given number of them are (or are not) a
  * clone.
  */
object CloneSources {

  /** A method of about 20 tokens a line over `n` lines: `n` = 3 is past 50 tokens, `n` = 1 under it. */
  def block(name: String, n: Int): String =
    s"  def $name(xs: Seq[Int]): Int = {\n" +
      (1 to n).map(i => s"    val v$i = xs.map(x => x * $i + 1).filter(_ > $i).sum\n").mkString + "    0\n  }\n"

  def source(obj: String, body: String): String = s"package a\n\nobject $obj {\n$body}\n"
}
