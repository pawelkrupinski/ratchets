`Till.kt` compiled (`kotlinc -jvm-target 17 -d classes Till.kt`, Kotlin 2.x; `META-INF` removed) and PIT 1.31.1's report over
those classes (`mutations.xml`: `MutationCoverageReport --targetClasses 'sample.till.*' --targetTests 'sample.none.*'
--outputFormats XML`, so every mutant is NO_COVERAGE). Rebuild the classes and the report together: PIT's `<index>` numbers the
instructions of the bytes it read.
