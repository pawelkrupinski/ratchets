# ratchets

Shared code-quality measures and ratchet gates: one implementation per measure, everything
repo-specific is a row in the consuming repo's own tables (`design-rules.tsv`, `ratchets.tsv`,
baselines, exception tables). Nothing consumer-specific (hostnames, client or table names) belongs
here; `bin/check-private-names` enforces that.

## Layout

- `python/ratchets/` the engine: baseline ratchet, exemption tables, trailers, gate base, drift,
  freshness, floors, quality and coupling ratchets, design rules, reports, lane tools. Tests in `python/tests/`.
- `jvm/` Scala 3 module with every Scala measure (source-level and bytecode-level) and config readers.
- `sbt/` one small source file that exports per-module class dirs, classpaths and Zinc relations for the measures (sbt 1 and 2).
- `defaults/` shared default limits (`design-rules.defaults.tsv`).
- `bin/` `test` (runs all suites), `secret-scan`, `check-private-names`.

The layout is filled in lane by lane; right now only the skeleton and the checks exist.

## Consuming

Pin as a git submodule at a tag (`vX.Y.Z`):

    git submodule add https://github.com/pawelkrupinski/ratchets vendor/ratchets
    git -C vendor/ratchets checkout v0.0.0 && git add vendor/ratchets

Python: run with `PYTHONPATH=vendor/ratchets/python`. sbt: point the quality subproject's source dirs at
`vendor/ratchets/jvm/...` and `vendor/ratchets/sbt`. CI: `actions/checkout` with `submodules: true`.

## Checks

- `bin/test` Python (`unittest`) and JVM suites; fails when any test fails.
- `bin/secret-scan` gitleaks over the working tree and history (`nix shell nixpkgs#gitleaks` if not installed).
- `bin/check-private-names` refuses known private names and IP literals in tracked files.

License: MIT.
