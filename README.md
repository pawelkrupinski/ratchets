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
- `bin/` `test` (runs all suites), `ratchets` (the repository's own gates), `secret-scan`, `check-private-names`.

The Python engine is in place (v0.1.0); `jvm/` and `sbt/` are still empty. The Python quality and design gates
(below) and the repository holding itself to them are v0.1.1.

## Python package (`python/ratchets/`)

- Engine: `baseline_ratchet` (one `Spec` per ratchet: check, update, the fall lock, renames, unadmitted kinds),
  `exemptions` + `reasons` (one exception-table model: `kind key added why [limit]`, the specific-why lint),
  `trailers` (the trailer placement and attribution rules), `tables` (CLI over every registered exception table).
- Could-not-measure checks, each exit 2: `floors` (vacuity floors; the engine neither judges nor records a vacuous
  measurement), `freshness` (measured rows older than an input), `drift` (a derived baseline equals its `--update`;
  every baseline file is derived or named hand-written), `gate_base` (the last green run of the gating workflow).
- Design-rules core: `rules_table` (+ `defaults/design-rules.defaults.tsv`), `model`, `naming`, `collaborators`,
  `design_lint`, `packages`, `splits`, `optional_booleans`, `thread_locals`, `python_facts`, `imports`, `scala_names`,
  `mobile_facts`, `shell_measure`, `workflow_runs`, `nosync_measure`, `sleep_rule`.
- Python gates, each `python3 -m ratchets.<gate> check|update [--root DIR] [--range A..B]...` (exit 0 holds, 1 violation,
  2 could not measure): `py_quality` (cognitive, cyclomatic, inner-defs, method-lines, file-lines, clone `copies`,
  import `cycle`; measure `py_measure`, `py_functions`, `py_clones`, `clone_groups`) and `design_check` (the design rules over
  the Python modules: naming, optional booleans, thread locals, effect/state/import-io/mixed, fan-out, data guard, distance;
  measure `design_measure`). Both read the tracked `.py` files under the registry's `python-roots` (`py_sources`), freeze
  what is past a limit in `quality-baseline` / `design-baseline`, and refuse a measure that read fewer files than its
  `floor` row (exit 2). A kept key is a dated row of `quality-exceptions` / `design-exemptions` (registered `table` rows).
- Seams: `tool_git`, `tool_process`, `seams/tool_files`, `atomic`, `ps_table`.

## Configuration (`ratchets.tsv`)

Everything repository-specific is a row of the consumer's `ratchets.tsv` at its checkout root (or `$RATCHETS_CONFIG`);
`python/ratchets/config.py` documents every row. In short:

    setting       design-rules | design-exemptions | sleep-table | concurrency-table | gate-workflow | main-branch |
                  main-ref | baselines-dir | python-library | scala-modules | scala-support-trees |
                  python-roots | python-test-markers | design-baseline | quality-baseline | quality-exceptions      <value>
    trailer       <Key>  <what it admits>          (beside Coupling, Complexity, Duplication, Length, Typing, Design, Naming)
    plumbing      <path prefix>  <why>
    table         <path>  trailers=Design:k1,k2;kinds=..;limited=yes|no;reason=specific|data-table;key.<kind>=<form>;only-keys.<kind>=..
    floor         <baseline>:<scanned name>  <N>
    share-floor   <baseline>:<kind>  <fraction>
    fresh-input   suffix|prefix|path  <value>
    drift-exempt  <file name>  <why>

A malformed row is exit 2 for every tool reading it.

CLIs (run from the consumer's checkout root with `PYTHONPATH=vendor/ratchets/python`):
`python3 -m ratchets.tables check|staged|list`, `python3 -m ratchets.freshness check <rows>...`,
`python3 -m ratchets.gate_base --after SHA --branch B [--since SHA]`, `python3 -m ratchets.trailers lint --range A..B`.

## Consuming

Pin as a git submodule at a tag (`vX.Y.Z`):

    git submodule add https://github.com/pawelkrupinski/ratchets vendor/ratchets
    git -C vendor/ratchets checkout v0.1.0 && git add vendor/ratchets

Python: run with `PYTHONPATH=vendor/ratchets/python`. sbt: point the quality subproject's source dirs at
`vendor/ratchets/jvm/...` and `vendor/ratchets/sbt`. CI: `actions/checkout` with `submodules: true`.

## Self-hosting

This repository is its own consumer: `ratchets.tsv` and `quality/` hold its registry, design rules, baselines and exception
tables, and `bin/ratchets [BASE..HEAD]` runs the table check, `py_quality`, `design_check` and the trailer lint over the
library's own Python. CI's `ratchets` job runs it on every push from the last commit the workflow passed (`gate_base`).

## Checks

- `bin/test` Python (`unittest`) and JVM suites; fails when any test fails.
- `bin/secret-scan` gitleaks over the working tree and history (`nix shell nixpkgs#gitleaks` if not installed);
  `bin/secret-scan-self-test` first proves it finds a credential planted at run time (CI runs this one).
- `bin/check-private-names` refuses known private names and IP literals in tracked files.

License: MIT.
