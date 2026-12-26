package ratchets.quality

/** The list-append rule's fixture (ListAppendsTest): compiled with the quality tests, its TASTy read by ListAppends.
  * Every line marked `// append` must be flagged, and no other line. Neither List rule reads this source in the real
  * measure (QualityReport.ListAppendShapesPath).
  */
object ListAppendShapes {

  type Rows = List[Int]

  /** An inline method hands its caller's argument back inside an Inlined tree. */
  transparent inline def same(inline values: List[Int]): List[Int] = values

  def appends(xs: List[Int], rows: Rows, x: Int): Seq[Any] = {
    var grown = xs
    grown :+= x // append
    Seq(
      xs :+ x, // append
      xs.appended(x), // append
      xs ++ List(x), // append
      xs :++ Seq(x), // append
      xs.appendedAll(Vector(x)), // append
      xs.concat(Some(x)), // append
      rows :+ x, // append
      Nil :+ x, // append
      (x :: xs) :+ x, // append
      xs.map(_ + 1) :+ x, // append
      xs.foldLeft[List[Int]](Nil)((accumulator, value) => accumulator :+ value), // append
      xs ++ same(List(x)), // append
      grown
    )
  }

  def notAppends(xs: List[Int], vector: Vector[Int], seq: Seq[Int], ys: List[Int], x: Int): Seq[Any] =
    Seq(
      vector :+ x,
      seq :+ x,
      xs.toVector :+ x,
      xs ++ ys,
      xs ++ List(x, x),
      xs ++ List(xs*),
      xs ++ same(List(x, x)),
      xs ++ List(),
      List(x) ++ xs,
      x :: xs,
      x +: xs,
      vector ++ List(x),
      (xs :: Nil) ++ List(ys, ys),
      List.newBuilder[Int].addOne(x).result()
    )
}
