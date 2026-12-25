package ratchets.bytecode

import java.nio.file.Files

import ratchets.LibraryTree
import ratchets.quality.{MixedMethods, MixedSite, QualityReport}

/** A class-file fixture's effect sites, written and read back as the effect sites file carries them, and the
  * `repeat-reads` rows of its source, keyed `Class.method`.
  */
object FixtureChains {

  def sitesOf(sources: Seq[MixedEffects.Source], rules: MixedEffects.Rules): Seq[MixedSite] =
    MixedMethods.sites(MixedEffects.sites(sources, rules).map(_.row))

  def repeatRows(path: String, sites: Seq[MixedSite]): Seq[(String, Int)] = {
    val measured = QualityReport.measure(Seq(QualityReport.SourceFile(path, Files.readString(LibraryTree.file(path)))))
    MixedMethods.repeatReads(measured, sites).map { case (key, n) => key.substring(key.lastIndexOf(':') + 1) -> n }
  }
}
