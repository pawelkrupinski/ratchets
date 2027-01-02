# ratchets

Shared code-quality measures and ratchet gates: one implementation per measure, everything
repo-specific is a row in the consuming repo's own tables (`design-rules.tsv`, `ratchets.tsv`,
baselines, exception tables). Nothing consumer-specific (hostnames, client or table names) belongs
here; `bin/check-private-names` enforces that.

## Layout

- `python/ratchets/` the engine: baseline ratchet, exemption tables, trailers, gate base, drift,
  freshness, floors, quality and coupling ratchets, design rules, reports, lane tools. Tests in `python/tests/`.
- `node/js-quality/` the JS/TS measure (a node package: ESLint, sonarjs, jscpd, dependency-cruiser pinned by its lock), run by `js_quality`.
- `node/stryker/` the StrykerJS log ignorer (below, "Wiring mutation (StrykerJS)").
- `jvm/` Scala 3 module with every Scala measure (source-level and bytecode-level) and config readers.
- `quality/` the library's own baselines, exception tables and (`quality/baselines/`) the rules its JVM self-measure reads.
- `sbt/` one small source file, `RatchetsExport.scala`, that exports each module's class directories and Zinc record for the
  measures (sbt 1 and 2; below).
- `defaults/` shared default limits (`design-rules.defaults.tsv`).
- `web/` the web page (below); `bin/ratchets-web-install` installs it as a service.
- `bin/` `test` (runs all suites), `ratchets` (the repository's own gates, with `api_guard`), `parity` (the consumer parity harness), `secret-scan`, `check-private-names` (its name list is not in the repository; see Checks).

The Python engine is in place (v0.1.0); `jvm/` holds the Scala measures (v0.4.0), `sbt/` the export (v0.2.1). The Python quality and design gates
(below) and the repository holding itself to them are v0.1.1. v0.2.0 injects every file, git, network and environment
read (the repository's own design baseline is empty); see the changelog.

## Python package (`python/ratchets/`)

- Engine: `baseline_ratchet` (one `Spec` per ratchet: check, update, the fall lock, renames, unadmitted kinds),
  `exemptions` + `reasons` (one exception-table model: `kind key added why [limit]`, the specific-why lint),
  `trailers` (the trailer placement and attribution rules), `tables` (CLI over every registered exception table).
- `overlap`: a row is frozen OR exempted, never both. Every gate that reads a baseline beside an exception table (`baseline_ratchet.check`,
  so py_quality, js_quality, file_quality, shell_gate and the JVM quality gate; `design_check`; the JVM coupling gate's `jvm-coupling-exceptions`)
  refuses a `kind key` both hold: exit 1, `<baseline> and <table> both hold <kind> <key>: a row is frozen (debt that only falls) or exempted
  (accepted with a reason), not both -- delete one`, per key. `update` never writes an exempted key to a baseline. `python3 -m ratchets.overlap
  list|check [--root DIR] [--pair BASELINE=TABLE]...` lists or refuses every overlap of a checkout: the registry's pairs and the pairs a consumer
  adds (a coupling baseline and its exemptions table, which no library gate reads).
- Could-not-measure checks, each exit 2: `floors` (vacuity floors; the engine neither judges nor records a vacuous
  measurement), `freshness` (measured rows older than an input), `drift` (a derived baseline equals its `--update`;
  every baseline file is derived or named hand-written), `gate_base` (the last green run of the gating workflow).
- Design-rules core: `rules_table` (+ `defaults/design-rules.defaults.tsv`), `model`, `naming`, `collaborators`,
  `design_lint`, `packages`, `splits`, `optional_booleans`, `thread_locals`, `python_facts`, `imports`, `scala_names`,
  `families`, `family_rows`, `family_python`, `family_python_run` (the family measure over Python), `family_js`, `family_js_run` (over JS/TS/Svelte; node side in `node/js-quality/family_*.js`),
  `mobile_facts`, `shell_measure`, `workflow_runs`, `nosync_measure`, `sleep_rule`.
- Python gates, each `python3 -m ratchets.<gate> check|update [--root DIR] [--range A..B]...` (exit 0 holds, 1 violation,
  2 could not measure): `py_types` (strict pyright's annotation debt per file; `pyright_run`, `node/pyright/`), `scala_warnings` (a Scala 3
  compile's lint and WartRemover warnings per kind and file, below), `py_quality` (cognitive, cyclomatic, inner-defs, method-lines, file-lines, clone `copies`,
  import `cycle`; measure `py_measure`, `py_functions`, `py_clones`, `clone_groups`) and `design_check` (the design rules over
  the Python modules: naming, optional booleans, thread locals, effect/state/import-io/mixed, fan-out, data guard, distance;
  measure `design_measure`). Both read the tracked `.py` files under the registry's `python-roots` (`py_sources`), freeze
  what is past a limit in `quality-baseline` / `design-baseline`, and refuse a measure that read fewer files than its
  `floor` row (exit 2). A kept key is a dated row of `quality-exceptions` / `design-exemptions` (registered `table` rows).
- `shell_gate` (`check|update [--root DIR] [--range A..B]... [--rows-out FILE]`, and `rows`: every measured row on stdout, nothing judged): bash is measured, not ratcheted like the rest. Every
  tracked shell script under `shell-roots` (a `.sh` / `.bash`, or an extension-less file with a shell shebang; a path matching the
  `shell-skip` regex, by default self-tests and `fixtures/`, is left out) is measured by `shell_measure`; a script past a limit
  (`shell-limits`: lines 150, decisions 10, function lines 50, nesting 4) is frozen in `shell-baseline` and only falls, no trailer admits a
  rise; a case right as it stands is a dated row of the `shell-exceptions` table; `--rows-out` writes every row past a limit for a
  consumer's own exception-table check. Floor row: `floor<TAB><baseline>:shell-scripts<TAB>N`; no tracked script at all is exit 2.
- `uncovered_gate` and `mutants_gate` (`check|update [--root DIR] [--range A..B]...`, exit 0 holds, 1 violation, 2 could not measure): the REPORT
  GATES. Each ingests the report an external tool wrote into one row per source file, limit 0, frozen in its baseline where a row only falls
  (coverage only rises, the tests only get sharper). Both tools are heavy, so they belong on CI (a scheduled or main job) which writes the report
  and then runs the gate over it; they are never part of a push's fast check. A row is per FILE, not per module: a module row lets tests added for
  one class pay for another's loss, and a file row names the class to cover. See "The report gates" below.
- `concept_gate` (`check|update [--root DIR] [--range A..B]...`, `rows`, and `groups`: every group ranked by tokens x members,
  both places and why they match): CONCEPT DUPLICATION, the same concept written twice with other names, other literals or a few
  tokens more or less, which the `copies` clone groups (50 identical tokens, names as written) cannot see. OPT-IN: no
  `concept-baseline` setting, no gate. Each function (and a script's own top-level statements, its imports, `sys.path` edits in any form (a
  method call, an assignment to it or a slice of it, `+=`, an `if` holding edits alone), the constants locating the script (path arithmetic over
  `__file__` alone: `HERE = os.path.dirname(os.path.abspath(__file__))`, `REPO = Path(__file__).resolve().parents[1]`) and
  docstring left out; such a path inside a function is one token) becomes a SHAPE: its syntax tree in pre-order, bound names as positional placeholders, free and member
  names as written, literals as their kind, types, decorators and docstrings dropped, keyword order and the operands of a lone
  `==` / `!=` / `is` canonicalised (`concept_units`, front ends `concept_python` over `ast`, `node/js-quality/concept_units.js`
  over the pinned `typescript`, Svelte `<script>` blocks included, and `ratchets.quality.ConceptUnits` over scalameta for Scala:
  every `def` with a body and every `val` / `var` bound to a lambda, implicit and `using` parameters bound like any other, ZIO /
  Quill DSL calls kept as the global and member names they are, a call's type arguments, a `new`'s class and a type pattern's type
  kept as names, named arguments sorted, a for-comprehension not desugared into its `flatMap` chain, a class body's own statements
  and the compiler's case-class members not read; the scaladoc of `ConceptUnits` holds every rule; `concept_swift` and
  `concept_kotlin` over the library's own reader (`concept_mobile_lex`, no dependency) for every `func` / `fun`, initialiser,
  accessor and computed property with a body, closures part of their holder, SwiftUI views and `@Composable` trees included:
  the body's tokens in order, not a syntax tree, so the operands of `==` are not ordered; `concept_mobile` holds every rule). `concept_groups` pairs two units of one shape (a function
  of calls alone, holding no decision, loop or computation, is compared with its literals kept: tables of calls match only
  with the same literals; inside any function, two or more consecutive bare calls of one receiver's one method -- `parser.add_argument(...)`
  rows -- are such a table and keep their literals' texts, so two mains adding other options do not match for their scaffold), two whose shapes are 85 % alike or more (difflib, no junk heuristic; candidates through a shared
  8-token window held by at most 40 units; sizes within 80 %), and (`concept_fragments`) a run of 35+ shape tokens two units
  share wherever it sits, names blinded, literals kept; a function needs 40 shape tokens and 2 statements;
  a Python def whose body is one delegation (`return f(...)` or a bare call, holding no logic) or a method that only stores
  values holding no logic into its receiver's fields (a constructor keeping its collaborators) is wiring, no unit, so no
  fragment either; a pair inside an
  already-found pair is that pair. The verdict is one row a language, `concepts-total <language>`
  (every group's member in it; limit 0), frozen in `concept-baseline`: each only holds or falls, no trailer admits a rise, and a refused
  `check` names the files whose `concepts <file>` rows rose. Those per-file rows say where the members are and are never
  judged: every `update` the total allows re-records them, so moving a member to a new or another file, splitting a file
  or extracting a helper that still matches the copy left passes. A group whose members ALL sit in files the baseline
  (the `--range` start's for a `check`; before the write for an `update`) holds no row for, in a language it held a total for, is
  refused even when the total holds: one commit fixing a duplicate cannot add another in new files. A split or an extraction leaves
  a member in a baselined file and passes. Accepted weakness: a pair moved wholly into new files in one commit is refused too (move
  one member per commit), and a new duplicate beside a baselined file's member still nets zero. A language joining (named in `concept-languages`, no row of its own yet) is frozen at what
  it measures, as opting in is: `check` refuses its new row until `update` records it, no trailer needed; a v0.39.0 baseline's one
  `concepts-total all` row gives way to the languages' rows in the bump commit's `update`, admitted only while the languages it
  covered (the registry's `concept-languages` at the newest commit holding it) together do not pass it, and a language it did not
  cover joins frozen; a refused migration says so and names the way out (migrate first, extract after). ACCEPTED WEAKNESS of every
  opt-in, as of v0.39.0's first freeze: the commit a language joins in may add a duplicate to it, frozen with what was there. A
  language named that reads no source (an empty or missing units file, roots holding nothing) is exit 2, never a fall to 0. A pair
  kept on purpose is a dated `concepts <file>` row of the
  `concept-exceptions` table (its `table` row `trailers=Duplication:concepts`): that file's members leave the total and are
  held to the row's limit. Settings: `concept-languages` (`py`, `js`, `scala`, `swift`, `kotlin`, the last two over the
  tracked files their `design-source` rows hold that ship, as the source rules tell (no test tree, `src/debug` or wholly `#if DEBUG`
  file);
  default `py`: the held Python of `python-roots`), `concept-js-roots`, `concept-scala-units` (default
  `target/self/concept-units.json`: the file the consumer's quality task writes with `ratchets.quality.ConceptUnits --root .
  --out <it>`, as it runs the other JVM mains; the gate works out the production Scala itself, as every JVM measure does: each
  tracked `.scala` under a top-level module's `src/main/scala`, the `excluded-module` rows of `quality/baselines/measure-rules.tsv`
  left out; it refuses, exit 2 naming each file, a units file missing, a source unread, one the file lacks or holds beyond that
  set, or one changed since, by its SHA-256), `concept-skip` (a path regex; by default tests,
  fixtures, `dist` / `build` / `vendor` / `node_modules` / `.yarn`, `.d.ts`, `.min.js`). Floor row
  `floor<TAB><baseline>:concept-files<TAB>N`, and `concept-files-<language>` for one language's files.
- Seams (the leaves, each an `adapter` row of the design rules; everything else receives them): `tool_git` (+ `GitRepo`, in-memory
  fake), `tool_process`, `tool_http` (+ `FakeHttp`), `seams/tool_files` (`Files`, in-memory), `atomic`, `ps_table`. `checkout.Checkout`
  bundles the three a gate reads of a checkout (`files`, `repo`, `registry`); `gate_run.main` and each CLI's `main` build them once
  per run (the composition roots), nothing below fetches them again.

## Configuration (`ratchets.tsv`)

Everything repository-specific is a row of the consumer's `ratchets.tsv` at its checkout root (or `$RATCHETS_CONFIG`);
`python/ratchets/config.py` documents every row. In short:

    setting       design-rules | design-exemptions | sleep-table | concurrency-table | gate-workflow | main-branch |
                  main-ref | baselines-dir | python-library | scala-modules | scala-support-trees |
                  python-roots | python-test-markers | design-baseline | quality-baseline | quality-exceptions |
                  quality-unadmitted | design-unadmitted      <value>   (the last two: kinds no trailer admits a rise of; `none` for none)
                  design-languages | design-introductions | design-split-credit      (the design gate over several languages, below)
                  python-extensionless       yes: a tracked extension-less file whose `#!` line names python is Python too (default no)
                  python-extra-rows | python-strict-files | pyright-python-env      <command>   opt-in commands, off by default: more quality rows
                  (a consumer's families), files held with no row past a limit, the directory of the python3 pyright resolves imports through
                  scala-warnings-files | scala-warnings-baseline | scala-warnings-trailer | scala-warnings-exceptions | scala-warnings-introductions      the Scala warnings gate (below)
                  suppress-warnings-exceptions      the second exception table of the JVM quality rows, `suppress-warnings` rows alone (below)
    trailer       <Key>  <what it admits>          (beside Coupling, Complexity, Duplication, Length, Typing, Design, Naming)
    plumbing      <path prefix>  <why>
    table         <path>  trailers=Design:k1,k2;kinds=..;limited=yes|no;reason=specific|data-table;key.<kind>=<form>;only-keys.<kind>=..
    floor         <baseline>:<scanned name>  <N>
    share-floor   <baseline>:<kind>  <fraction>
    fresh-input   suffix|prefix|path  <value>
    drift-exempt  <file name>  <why>
    design-source <language>:<prefix|contains|suffix>  <text>     which files of swift, kotlin or js (js: its roots) the design gate holds
    design-modules <language>  <command>                           js: the command whose stdout is the modules' facts as JSON
    table-language <path>  <Language>[,<Language>...]              what a registered baseline or exception table holds (`measurement`: no code);
                                                                   `python3 -m ratchets.tables languages` refuses a registered table with none

A malformed row is exit 2 for every tool reading it.

CLIs (run from the consumer's checkout root with `PYTHONPATH=vendor/ratchets/python`):
`python3 -m ratchets.tables check|staged|list`, `python3 -m ratchets.freshness check <rows>...`,
`python3 -m ratchets.gate_base --after SHA --branch B [--since SHA]`, `python3 -m ratchets.trailers lint --range A..B`.

## The design gate over several languages (`design_languages.py`)

`python3 -m ratchets.design_check` reads the languages of the `design-languages` setting (default `py`, so a registry that says
nothing keeps the Python-only gate): `py` (the tracked files under `python-roots`), `scala` (`scala-modules`,
`scala-support-trees`: names and three-state booleans from the text), `swift` and `kotlin` (the tracked `.swift` / `.kt` files,
narrowed by `design-source <language>:prefix|contains|suffix <text>` rows; a file is held when it matches a row of each match kind
the language has) and `js` (no parser here: `design-modules js <command>` names a command run from the checkout's root whose
stdout is a JSON array of module facts, the shape in `design_js.py`; `design-source js:prefix` rows say which keys are JS). Without a `design-modules js` row, a `quality-language js` row with `areas=`
is enough: the library runs its own report over the checkout being measured (an introduction's detached worktree too), reads the
production files' facts (self-tests left out; `.svelte` scripts included), and takes the areas' production paths as the JS keys
unless `design-source js:` rows name them (which then also narrow the files held). A failed report is exit 2, never an empty list. One
baseline holds every enabled language's rows; `check --languages A,B` holds only those (`update` always measures all). Each
language reads a `scanned` row (`python-files`, `scala-files`, ...) for the vacuity floors.

Two more behaviours, both off by default. `design-introductions <path>` (a registered `table` row with `trailers=Design:scope`)
is THE INTRODUCTION: a push adding a `scope <path prefix>` row (date, a specific why, its limit) may freeze up to that many NEW
findings under the prefix in the baseline, once: those the measure finds at the commit adding the row, at most at their value
there, less the keys that commit's design exemptions table keeps (they are never baseline rows, so the limit does not count them); a finding a later commit of the same push brings is growth like any other (`design_scopes.py`). `design-split-credit yes` lets a commit whose final trailer
block says `Coupling: split of <X> into <A>[, <B>]` raise its importers' fan-out where `splits.py` proves the use moved, measuring
both sides of the commit in detached worktrees (`design_split.py`); with it on, no other `Coupling:` trailer raises a Coupling kind.

## The file-level quality gates (`file_quality.py`, `js_quality.py`)

Opt-in, one `quality-language<TAB><language><TAB><options>` row each (`quality_languages.py` documents the options); a registry
with no such row measures and holds none of them. Each language has its own baseline (`baseline=`, default
`quality/<language>-quality-baseline.tsv`) and is held by the Python gates' engine; the limits are the design rules'
(`cognitive`, `cyclomatic`, `method-lines`, `file-lines`, `clone-tokens`, and for JS `inner-defs`, `fanout`, `distance`,
`distance-min-modules`); a key kept on purpose is a dated row of the `quality-exceptions` table (its `table` row names the
trailers; a row's owner is its first file's suffix). `quality-language-unadmitted` (default `all`: no trailer admits a rise),
`lizard-version` (the one lizard the Swift and Kotlin measures run under) and `floor` rows `<baseline>:<language>-files` are the
other settings.

    python3 -m ratchets.file_quality check|update [--languages swift,kotlin,nix,terraform,twirl] [--range A..B]...
    python3 -m ratchets.js_quality   check|update [--range A..B]...

- `swift`, `kotlin`: each function's cognitive and cyclomatic complexity and lines through lizard (the consumer's environment
  installs it; `import lizard` must find it), each file's lines, clone groups of 50+ tokens (comments and `import` / `package`
  lines left out). `generated-start=` / `generated-end=` regexes mark a generated block inside a hand-written source: its lines
  count toward no file's length, its tokens toward no clone. `held-prefix` / `held-contains` / `held-suffix` say which files are
  gated; the rest are measured and reported only.
  lizard (1.26.1) misreads some Kotlin shapes and one of both languages, so it is handed a text changed there and nowhere
  else, every line kept (`lizard_text.py`): a Kotlin `->` outside a `when` body (a lambda's parameters, a function type) is
  blanked, and what follows a `,` that lizard would drop as a declared name (`{`, `}`, in Kotlin also `when` and `->`) gets a
  `_` before it. Labels (`return@each`, `break@outer`, `this@Outer`, Swift's `break outer`) and enum entries with constructor
  arguments or bodies read right and are left alone. It also measured no Kotlin extension function and none whose backticked name
  has spaces: the receiver is blanked (the row is keyed by the function's own name) and the name's other characters become `_`.
  A Kotlin `import` line is blanked too: an imported `get` or `set` read as a property accessor. Still lizard's own, and unchanged:
  an `interface` body is not measured, and a function inside an expression body counts in the function holding it.
- `nix`, `terraform`, `twirl`: file lines and clone groups (comments left out of the tokens; a Twirl file's inline style and script
  comments too). A declarative file has no exception row.
- `js`: `areas=<file>` (`name<TAB>kind<TAB>path path ...`, kind `globals` for classic browser scripts coupled through
  `/* global */` lines or `imports` for ES modules, CommonJS and TypeScript) names the production areas; the library's node package
  measures them (cognitive, cyclomatic, inner defs, function and file length, jscpd clone groups, dependency-cruiser module cycles)
  and its pinned tools install once per lock into `$RATCHETS_TOOL_CACHE` (else `$XDG_CACHE_HOME/ratchets`, else `~/.cache/ratchets`).
  `extra-rows=<command>` adds `kind<TAB>key<TAB>value` rows from a command run at the checkout's root: what this library does not
  measure (families of implementations, scripts inlined in templates). Fan-out and distance are `design_check`'s;
  `report.js` also writes the `modules.json` facts (`facts.js`) a consumer's `design-modules js` command can print (a `.svelte` file's facts are its `<script>` blocks').
  A SCOPED areas file (an area of kind `production` or `report`, never mixed with `globals` / `imports`; the dashboard's) adds,
  all opt-in by that file: `.svelte` files (their `<script>` blocks and markup handlers, `svelte-eslint-parser`; their clones are
  the script blocks'; imports compile through the pinned `svelte` with the `<style>` blocks blanked), a path `!glob` leaving out
  what it matches (fnmatch: `*` crosses `/`; also read by the gate's held paths), `alias<TAB>import prefix<TAB>path` rows for an
  import only a bundler resolves, ONE coupling graph over every area (`report` areas are measured, never held), the
  rows `parameters <file>:<function>` (Complexity), `fanout <file>` and `distance <directory>` (Coupling) in the baseline
  next to `cycle` (so a scoped baseline holds them where the other dialect leaves them to the design gate), a family row
  held wherever it lies (tests included), `coverage.tsv`, and exit 2 when an area path holds no source file, ESLint
  skipped a file or an import no file, package (a tracked `package.json`'s) or alias row explains. A key of the `quality-exceptions`
  table may name a directory (a `distance` row). The report is `node report.js ... [--production-only]`; the gate passes it.

## Consuming

Pin as a git submodule at a tag (`vX.Y.Z`):

    git submodule add https://github.com/pawelkrupinski/ratchets vendor/ratchets
    git -C vendor/ratchets checkout v0.2.0 && git add vendor/ratchets

Python: run with `PYTHONPATH=vendor/ratchets/python`. sbt: compile `vendor/ratchets/sbt` into the meta-build (a
`project/ratchets.sbt` holding `Compile / unmanagedSourceDirectories += baseDirectory.value.getParentFile / "vendor" /
"ratchets" / "sbt"`) and point the quality subproject's source dirs at `vendor/ratchets/jvm/...`. CI: `actions/checkout`
with `submodules: true`.

## The build export (`sbt/RatchetsExport.scala`)

An auto plugin on every JVM module: `<module> / ratchetsExport` compiles the module and writes its Compile analysis to
`<build root>/target/ratchets/<module id>.tsv` (`<module> / ratchetsExportTest` writes the Test analysis to `<module id>.test.tsv`), so the bytecode measures read a plain file instead of Zinc's API (which
differs between sbt 1 and 2). The same source compiles in sbt 1 (Scala 2.12) and sbt 2 (Scala 3). Each file is written beside its target and renamed over it in one atomic move, so a measure reading it meanwhile sees the old export or the new one, never none. `ExportedModule.read(file)`
(in `jvm/`, `ratchets.bytecode.ExportedModule.read`) gives an `ExportedModule` back and refuses (fails the task) a file of another format or a malformed row.

    ratchets-export<TAB>1                  first line; the format's version
    module<TAB><id>
    class-directory<TAB><path>             Compile's class directory
    class<TAB><source><TAB><class>         a class (source name) a source defines        (Relations.classes)
    product<TAB><source><TAB><class file>  a class file compiled from a source           (Relations.products)
    binary<TAB><class><TAB><binary name>                                                 (Relations.productClassName)
    internal<TAB><class><TAB><class>       a dependency inside the module                (Relations.internalClassDep)
    external<TAB><class><TAB><binary name> a dependency on another module's class        (Relations.externalClassDep)
    abstract<TAB><class>                   its recorded API is a trait or abstract class (Analysis.apis)
    uses<TAB><class><TAB><name>            a name the class uses                         (Relations.names)

A source is its path from the build root (absolute when outside it); class files and directories are absolute. Rows keep
Zinc's own order, which is not stable between compiles: a measure that keeps one of several (a collaborator's example
implementation) sorts them by class name first.

## Scala warnings (`python/ratchets/scala_warnings.py`, `<configuration> / ratchetsWarnings`)

Stricter Scala checks (scalac's `-W` lints, WartRemover's warts) turned on as WARNINGS in a compile of the consumer's own,
counted per kind and source file and frozen: a file's row only falls, a file without one gains none. The consumer's everyday
compile keeps `-Werror` and never sees them: a `lint` configuration compiles the same sources a second time, into its own
classes and Zinc analysis (both incremental), and `<module> / Lint / ratchetsWarnings` (the export plugin, every module) writes
what that compile reported, as Zinc recorded it, to `<build root>/target/ratchets/<module id>.lint.warnings.tsv` (Compile's
own to `<module id>.warnings.tsv`, Test's to `<module id>.test.warnings.tsv`), each warning once however many cycles of an incremental
compile recompiled its source (no clean needed before a run). The worked wiring, run on
`python/tests/fixtures/scala-warnings/project` (sbt 2.1.2 and 1.13.2, Scala 3.10.1, WartRemover 3.6.3: `compile` passes under
`-Werror`, the lint compile reports every planted warning):

    // project/plugins.sbt: addSbtPlugin("org.wartremover" % "sbt-wartremover" % "3.6.3") beside the export plugin
    import ratchets.build.RatchetsExport

    lazy val Lint = config("lint").extend(Compile)

    val lints = Seq("-Wunused:all", "-Wvalue-discard", "-Wnonunit-statement", "-Wsafe-init")
    val warts = Seq(Wart.OptionPartial, Wart.IterableOps, Wart.TryPartial, Wart.Null, Wart.Var, Wart.Return, Wart.Throw,
      Wart.AsInstanceOf, Wart.IsInstanceOf, Wart.NonUnitStatements, Wart.StringPlusAny, Wart.DefaultArguments, Wart.Any,
      Wart.ToString, Wart.PlatformDefault, Wart.Equals)

    lazy val root = (project in file("."))
      .configs(Lint)
      .settings(
        scalacOptions += "-Werror",
        inConfig(Lint)(Defaults.compileSettings),
        Lint / sourceDirectories := (Compile / sourceDirectories).value,
        Lint / unmanagedSourceDirectories := (Compile / unmanagedSourceDirectories).value,
        Lint / scalacOptions := (Compile / scalacOptions).value.filterNot(_ == "-Werror") ++ lints,
        Lint / compile / wartremoverWarnings ++= warts,
        RatchetsExport.warningsIn(Lint)
      )

then `sbt "Lint/ratchetsWarnings"` and `python3 -m ratchets.scala_warnings check` (`update` records a fall; `warnings` lists
each warning with its kind). Put the settings on every module that holds production Scala. A switch read from the environment
at load (`sys.env`) is no substitute: sbt 2's thin client runs the command in a server started earlier, which keeps the
environment it started with.

The file, written whole by one rename (a reader sees the old or the new one), its rows sorted:

    ratchets-warnings<TAB>1                       first line; the format's version (any other is refused)
    module<TAB><module id>
    source<TAB><path>                             each source the compile read, from the build root
    warning<TAB><path><TAB><line><TAB><message>   each warning: its message's first line, colours stripped, tabs made spaces

A warning's kind comes from its message (Scala 3.10.1's texts), not its diagnostic code: sbt 2 restores a cached compile's warnings
without the code. Kinds, each with limit 0:

    wart-<name>         a WartRemover wart, its name in kebab case: `[wartremover:OptionPartial]` is `wart-option-partial`,
                        `AsInstanceOf` `wart-as-instance-of`; every wart WartRemover 3.6.3 has for Scala 3; another (a custom wart) is `wart-other`
    unused-<choice>     -Wunused by choice: unused-imports, unused-privates, unused-locals, unused-explicits, unused-implicits, unused-patvars
    value-discard       -Wvalue-discard          nonunit-statement   -Wnonunit-statement
    infer-union         -Winfer-union (E225)     unreasonable-catch  -Wunreasonable-catch (E235)
    safe-init           -Wsafe-init (the initialization checker)
    scalac-other        any other warning (a deprecation, a pure expression in statement position, ...)

Baseline `scala-warnings-baseline` (default `quality/baselines/scala-warnings.tsv`), rows `<kind><TAB><file><TAB><count>`. The
files read are `scala-warnings-files` (space-separated globs from the root, default `target/ratchets/*.warnings.tsv`: narrow it
to `target/ratchets/*.lint.warnings.tsv` when Compile's export is written too). No trailer admits a rise by default;
`scala-warnings-trailer` names one, the way a consumer freezes the rows of a check it has just turned on. Could not measure
(exit 2): no file matches, a file of another format or a malformed row, two files that read one source, no source read, or fewer
sources than `floor<TAB><baseline>:scala-sources<TAB>N`. A compile that fails deletes its warnings file, so a red compile is exit
2, never yesterday's rows.

ADDING A KIND to a baseline that exists (a release that measures one more kind, a flag just turned on): the baseline holds no `limit<TAB><kind><TAB>0`
row of it, and `check` is exit 2 ("no `limit<TAB><kind><TAB>N` row"), could not measure, not a verdict about the code. It is the rule of every
baseline ratchet (`baseline_ratchet.limit_of`: a kind with no `limit` row has no limit to hold a row to), not one of this gate. Run
`python3 -m ratchets.scala_warnings update` once and commit the baseline: it writes `limit<TAB><kind><TAB>0` and a row for each file the
compile reports the kind in. That first `update` needs no trailer (the change that adds a kind's `limit` row opts the kind in, as `opted_in` reads it); a
kind already recorded that later gains rows is refused as above, unless an introduction or the trailer admits them.

A kind a compile newly measures (a flag just turned on) is frozen once by an INTRODUCTION, the design gate's mechanism
(`design_scopes.py`) keyed by kind, never by the trailer: `scala-warnings-introductions <path>` names a registered `table` row
(`trailers=Warnings:kind`) and the push that first measures the kind adds a row `kind<TAB><kind><TAB><date><TAB><a specific why><TAB><limit>`
(its commit carries `Warnings: <why>`). In that push alone the baseline may take the kind's file rows the measure finds, at most their
value, while they number at most the limit; the row stays, so a later push adding a row of that kind is refused like any other, and
a kind with no row stays refused. The measure judged is the checkout's own (the warnings files are build output no commit holds), so
the limit is what bounds the freeze: set it to the count of files `update` writes.

A warning that is right but whose alternative is worse (a reflection cast, a null a Java API requires, an enum name as a wire form, a
guard-clause return) is kept on purpose, not frozen: `scala-warnings-exceptions` (default none) names the gate's exception table, the
library's one exception model (`exemptions.py`, the same as `shell-exceptions`), registered with a `table` row (`limited=yes`, its
`trailers=` naming the kinds it may hold). A row is `<kind><TAB><file><TAB><added YYYY-MM-DD><TAB><why><TAB><limit>`, keyed like the
baseline's: it keeps up to `limit` warnings of that kind in that file, which then never reach the baseline. More is GREW, fewer is refused
until the limit is lowered, none left is stale ("within its rule now: strike its exemption"), and the why is held specific by the one
reason lint every table shares. A kind and file the table and the baseline both hold is refused (a row is frozen or exempted, never both).
The results artifact lists the rows under `exceptions` for the kind, so the web page counts them as exempted. Unlike `@SuppressWarnings`,
a row hides no future warning in its scope and carries a reviewed reason; a consumer reaches 0 frozen by moving each reviewed site here.

## Parity (`bin/parity`, `python/ratchets/parity.py` and `parity_run.py`)

A release must not move a consumer's rows, verdicts or baselines unless the release says so. `bin/parity` (run from a
disposable consumer checkout with the candidate as its `vendor/ratchets`) compares the consumer's own measuring code (before)
with the library (after):

    bin/parity rows     --before DIR --after DIR [--expected FILE] [--ignore-scanned]
    bin/parity verdicts --before CMD --after CMD [--branch origin/main] [--count 200] [--fixtures FILE] [--min-ranges N] [--jobs N] [--expected FILE]
    bin/parity updates  --before CMD --after CMD --file BASELINE... [--expected FILE]

- `rows`: every measured TSV equal as a multiset of lines; a file only one side wrote is a difference. `--ignore-scanned`
  drops the vacuity floors' `scanned` counts (only when the floor rule changed).
- `verdicts`: both judges run (`{range}` becomes `SHA^..SHA`) over the newest N first-parent commits of the branch and over
  each fixture row (`name<TAB>range<TAB>refused|held`); exit code and every line said must match. A fixture the before judge
  does not answer as its row says, or a judge that could not judge any range, is exit 2, not a pass. `--jobs N` runs N
  calls at a time (default 1): a judge that measures the whole tree on every call takes tens of seconds, times ~400 calls.
  The judges run with `$RATCHETS_MEASURE_CACHE` set to a directory of the run (see `measure_cache.py`): the library's own measures
  keep each file's answer there, so the tree is measured once per library side, not once per call.
- `verdicts --expected FILE` (the same file `rows` takes, no second list): a verdict difference is accepted only when EVERY
  differing line names a key that a declared row difference covers. A declared row `file<TAB>-|+<TAB>kind<TAB>key<TAB>value<TAB>why`
  declares the key `kind key`; a line names it when it says `kind key` as whole words (`effect a.py:f` in `- effect a.py:f new at 3`,
  `effect a.py:f: 3, past its baseline 2`, `limit fanout raised 9 -> 10`; not `effect a.py:f2`, `effect a.py`, `xa.py:f`).
  A gate the range flips between held and refused also changes its keyless frame: its summary (`design rules: within <baseline>
  (0 rows past a general rule)`), the header over its rows (`DESIGN RULES GREW past <baseline>:`) and the advice under them. Such a
  line is accepted only when (a) it is a library gate's frame as `frame_text.py` prints it (`gate_frames.py` builds each gate's from
  its own `spec_for`; the registry's parts, a baseline path or an admission sentence, are left open), and the advice only where it
  closes that gate's block; (b) the same difference holds at least one row of THAT gate, an `  - ` item under one of its headers; (c)
  every such row names a declared key. A row is the gate's by where it is printed, never by its kind (gates share kinds).
  Stays red, each named: a line naming an undeclared key, a line naming no key that is no gate's frame (another tool's output),
  a frame line whose gate has no differing row or an undeclared one (a truncation item `  - ... and N more` hides keys, so it
  is an undeclared row), an exit-code change with no differing line to explain it, and an exit 2 (could not judge) on either side, whatever line it printed. A release that changes the measure thus declares its row differences once and both
  `rows` and `verdicts` accept them (the consumer's old tables make the old judge and the new one differ on exactly those keys).
- `updates`: each command runs in its own copy of the checkout; the named baselines must be byte-identical, and the commands
  must exit alike.
- `updates --expected FILE` (the same file again): a release that adds findings makes the library's update write other rows,
  or refuse (exit 1: `<tool>: refusing to record a rise ...:` or `<tool>: RISES RECORDED IN ...:` over the rows). A baseline
  difference is accepted only when, with every row `kind<TAB>key<TAB>...` whose `kind key` is declared taken out of both
  files, the bytes are identical (a changed header, comment, order, line ending or an undeclared row stays red, named
  `UNEXPLAINED <file>: + <line>`; so does a baseline only one update wrote). An exit difference is accepted only as a success
  (0) beside a refusal (1) whose differing output the `verdicts` rule above explains (declared keys, and the frame of the gate
  they flipped: its `wrote` summary and the two update headers, `frame_text.py`) and whose refusing side names at least one
  declared row. Any other exit pair (a 2, say), an exit change with no differing line, or a refusal naming an undeclared key
  stays red, each line named `UNEXPLAINED`. Outputs are compared only when the exit codes differ, as without the flag.
- An intended difference is a row of the consumer's expected-diff TSV (kept in the consumer repository, passed as `--expected`) (`file<TAB>-|+<TAB>line<TAB>why`; the why is
  linted like an exemption's). A row no difference matches is stale and fails.
- Exit 0 identical, 1 a difference (printed), 2 could not compare.

The consumer's parity workflow and its expected-diff TSV live in the consumer repository, not here (a private consumer's
sources must not be printed in this public repository's logs). The workflow swaps `vendor/ratchets` to a tag (the newest by
default, nightly and on dispatch) and runs the three comparisons through the consumer's own `bin/library-parity` script.

## Self-hosting

This repository is its own consumer: `ratchets.tsv` and `quality/` hold its registry, design rules, baselines and exception
tables, and `bin/ratchets [BASE..HEAD]` runs the table check, `api_guard`, `py_types` (strict pyright over `python/ratchets` and `python/tests`, zero debt),
`shell_gate`, `py_quality`, `design_check`, `naming_lint` and the trailer lint over the library's own Python. Not run here: the families gate
(held until the family rules are unified), the JS gate over `node/js-quality` (its parser imports `espree` and
`@typescript-eslint/typescript-estree` come transitively and no package row explains them: a library gap). The shell gate holds `bin/`. CI's `ratchets` job runs it on every push from the last commit the workflow passed (`gate_base`).
The library's own Scala is held too: `bin/ratchets` first runs `bin/measure-self` (`sbt measureSelf` in `jvm/`: the quality, effect and coupling measures over `jvm/src/main/scala`, rules in `quality/baselines/`), then `jvm_gate` judges the rows (above, v0.26.0).

The JVM module's statement coverage is held the same way: `bin/ratchets` then runs `bin/measure-coverage` (the specs and the report mains on the minimal and maximal consumers under sbt-scoverage, after a `clean`: a cached sbt 2 test run writes no coverage data), and `uncovered_gate` judges `target/self/scoverage.xml` against `quality/uncovered-baseline.tsv`: the uncovered statements per file only fall.

## Releasing (`bin/release`)

Never `git tag`: `bin/release vX.Y.Z` (from a checkout whose HEAD is the pushed origin/main commit that carries the release: `version.py`
and the changelog's newest `### vX.Y.Z` heading both say the tag). It fetches, then refuses, saying every reason (exit 1), unless HEAD is
origin/main's, the tag exists neither locally nor on origin, the version file and the changelog say the tag, and every workflow of that
commit's own CI run is completed success (pending, missing or red refuses; `gh` or `git` not answering is exit 2, never a pass). Only then
it makes an annotated tag (message: the commit's title) and pushes the tag. A published tag is never moved: a bad release is fixed by the
next one. CI backs it: the `release-tag` job fails any pushed `vX.Y.Z` tag whose `version.py` or changelog does not say it
(`bin/release --check-tag TAG`).

## Checks

- `bin/test` Python (`unittest`) and JVM suites; fails when any test fails. Among them `test_release_end_to_end.py`, a measure-changing
  release driven end to end before any tag: a tiny consumer repository built in a temp dir, judged by this checkout's library
  (`before`) and by a copy of it with a test-only measure switch (`after`: the naming rule reads `Keeper`, no longer `Handler`), so
  a row rises under a newly introduced scope, one falls, an exemption is struck and a key is kept. Through the entry points a
  consumer runs (`parity_run rows|verdicts|updates --expected`, `design_check check --range` over the bump introducing the scope)
  it must be green with every difference declared (the after update refusing declared rows under a scope it introduces, on
  stderr, included), and red, naming what is left, for each undeclared variant alone: a new row, a
  fall, a struck exemption, an exit change with no differing line, another gate's frame line, a later commit's finding under
  the scope, a key the exemptions table does not keep. About 20 s.
- `bin/secret-scan` gitleaks over the working tree and history (`nix shell nixpkgs#gitleaks` if not installed);
  `bin/secret-scan-self-test` first proves it finds a credential planted at run time (CI runs this one).
- `bin/check-private-names` refuses the private names of a list that is not in the repository (one regex per line; `code:` limits a
  line to library code): `--names FILE`, `$RATCHETS_PRIVATE_NAMES` (CI: the `RATCHETS_PRIVATE_NAMES` Actions secret), the
  gitignored `.ratchets-private/private-names.txt`, or `~/.config/ratchets/private-names.txt`. No list = exit 2.

## The JVM measures (`jvm/`)

PUBLIC API: every public member of the Scala under `jvm/src/main/scala` is the library's API, held in `api-snapshot.txt` by `api_guard` (a
change needs a `BREAKING:` line naming it). Mark an internal member `private` or `private[ratchets]` and it is not on the surface. Every public `val` and `def` states its type (`ApiSurfaceTest` refuses one that does not, naming file:line), so the snapshot compares every type.

Scala 3, packages `ratchets.quality` (the source-level rules: sizes, complexity, clones, list rules, families, the quality
report), `ratchets.bytecode` (the class-file measures: coupling, data coupling, written code, mixed effects, class cycles,
exemption slack, dead code, the move simulation) and `ratchets.config` (the rows a consumer sets). A consumer compiles
`jvm/src/main/scala` into one of its own modules and runs the mains below with the export files of its modules in one directory:

    CouplingReport    --root R --exports DIR --layers F --exemptions F --measure-rules F --effect-rules F [--exempted OUT] <outputs...>
    EffectSites, ClassCyclesReport, CouplingSimulate, ExemptionSlackReport, DeadCodeReport   (same options, their own outputs)
    QualityReport     --root R --rows F --report F ...

`CouplingReport` also judges the exemption table: `--exempted OUT` writes `kind subject measured limit verdict` for every row, and a row
that exempts nothing (its subject within its limit, gone, or no longer judged) is refused after the outputs are written (exit 1; exit 2 when
nothing could be measured), for every kind (`ExemptionStatus`). A row of a kind the measure reads (`root`, `class`, `registry`, `config`,
`package`, `foundation`, the data kinds, `ce-foundation`, `module-foundation`) is stale only if the measure, re-run with it and the stale
rows above it taken away together, adds or raises no row (a `ce` within the new-package limit included): the stale rows can all be
deleted in one commit.

`CouplingReport` also writes `limits.tsv` beside its fan-outs output (the rows output when it has none), on every run: one row
`section<TAB>name<TAB>value<TAB>source` per effective limit (`limit`: fan-out, distance, new-package Ce, every data-rule limit and cut; `measure`:
the measure versions; `kind`: the baseline header's row kinds). Read limits from here, not from the library's source.

`DIR` holds `<module>.tsv` and `<module>.test.tsv` (the export above), `coupling-modules.tsv` (`module<TAB>deps,comma`),
`dead-code-modules.tsv` (`module<TAB>production|support`) and `library-jars.txt`. What was constants in the consumer's code is a
row: `measure-rules.tsv` (`root-package`, `controller-type`, `route-interpreter`, `no-auth-route-interpreter`, `profile`,
`excluded-module`, `test-kit-module`, `wire-module-suffix`, `wire-path-contains`, `wire-path-suffix`, `not-entity-id`,
`total-get-holder`, `abstractness`, `id-name`, `test-tree`, `test-method-lines`, `parameters-rule`, `opt-in`, `implicit-allowed`; each `kind<TAB>value<TAB>why`) and the `task-armer` and `route-builder` rows of the effect rules.
`jvm/build.sbt` builds and tests the measures on their own.

### The per-source Scala rules (`SourceRules`)

`QualityReport` writes ten more per-source kinds, each over the production sources' parsed trees (a comment, a string literal or an
`import` never counts), limit 0, one row `<kind> <path> <count>` a source: a consumer's first `update` freezes today's rows and a row only
falls. A site that must stay (a composition root, a command-line main) is a dated row of the consumer's exception table with its reason.

| kind | counts |
|---|---|
| `catch-all` | an arm of a `catch`, `.recover`, `.recoverWith`, `.handle`, `.handleWith` or `.catchSome` that catches every error: `case _`, `case e`, `case _: Throwable`, `case e: Throwable`. `NonFatal(_)`, a named type, `Exception` and a guarded arm are not counted; a `case _ =>` of an ordinary `match` never is. Not read: ZIO `.catchAll`/`.catchAllCause` and cats `.handleError`, which take a function (whether it catches a `Throwable` is a type the source does not hold). `swallowed-error` is the different question (the arm drops the error); one arm can be both |
| `impl-suffix` | a class, trait, object or enum named `...Impl` |
| `magic-duration` | a number-built duration (`30.seconds`, `Duration(5, SECONDS)`, `FiniteDuration(5, ...)`, `Duration.ofMillis(250)`) anywhere but as the whole right-hand side of a `val` (any modifiers) naming it |
| `println` | `println`, `print`, `printf` (also `Console.`/`Predef.`, or passed as a function: `foreach(println)`) and `System.out` / `System.err`. A method of your own named `print` is counted |
| `await-unsafe` | `Await.result`, `Await.ready`, `Unsafe.unsafe` and any `unsafeRun*`, in a source that is no adapter (see below) |
| `raw-sql` | the `sql` and `infix` interpolators, and `executeQuery` / `prepareStatement` called with an argument (a prepared statement's own `executeQuery()` is not) |
| `pool-creation` | `Executors.new*`, `new ThreadPoolExecutor`, `new ScheduledThreadPoolExecutor`, `new Thread` (also anonymous). One count a site: a consumer exempts a source once it has verified that its pool has a shutdown path (stop taking work, `shutdown`, `awaitTermination` with a bound) |
| `loop-query` | an N+1 heuristic: a call on a value named `...Repo`, `...Repository` or `...Dao` (or declared in the same source with such a type) inside the lambda of `foreach`, `foreachZIO`, `foreachPar`, `traverse`, `traverse_`, `parTraverse`, `mapAsync`, `ZIO.foreach*`, `Future.traverse`, or of `map`, `flatMap`, `collect`, `filter`, `exists`, `forall` on a receiver spelled as a collection (`.toList`, `.toSeq`, `.toVector`, `.toSet`, `.zipWithIndex`, `.grouped(...)`, `.iterator`, `.view`, `.keys`, `.values`) |
| `default-collaborator` | a parameter (method, constructor, case class) whose default builds or names something that reaches the world, judged by NAME (the rule sees no types): the parameter's type, or a name in the default's head chain (`Clock.systemUTC()`, `new HttpClient(c)`), ends with a role (`Clock`, `Client`, `Repo`, `Repository`, `Dao`, `Executor`, `ExecutorService`, `ExecutionContext`, `Scheduler`, `Port`, `Gateway`, `Store`, `Sender`, `Publisher`, `Backend`, `Connection`, `DataSource`, `Pool`, `Random`, `Timer`, `Service`, `Provider`, `Executors`); or the default calls `now`, `randomUUID`, `currentTimeMillis`, `nanoTime`, `getenv` or `getProperty`; or it is `new X(...)` of any class but the plain data ones (strings, collections, arrays, `BigDecimal`, `Date`) |
| `default-boolean` | a parameter typed `Boolean` (also `scala.Boolean`, `java.lang.Boolean`) with a default, whatever the default. `Option[Boolean]` is `optional-boolean`'s |

`default-collaborator` and `default-boolean` replace WartRemover's `DefaultArguments` (the owner, 2026-12-25: only a collaborator or a Boolean
default is a smell; a data default such as a JSON field's `= None` is fine). Not counted: `None`, `Nil`, literals, a named constant
(`timeout: FiniteDuration = DefaultTimeout`), `Seq.empty`-like values, a case class's `apply` (`Money(1, EUR)`), and a pure value
(`codec: Codec = Codec.UTF8`, `Duration.Zero`: no role name, so it is data). It is a heuristic over names: a domain case class named like a
role (a `Client` entity, a `Store` value) is a false positive (a row of the consumer's exception table), and a default behind a name that
carries no role (`= defaultThing` of a parameter typed `Thing`) is not seen. A default that is no call is judged by its last name alone: a
constant or enum case selected off a role-named object (`path: String = PaymentClient.DefaultPath`, `kind: Programme = ShopClient.Programme`) is
data, while `Clients.HttpClient` (a role-named member) and any call (`PaymentClient.default()`) still count. To move from WartRemover: drop `Wart.DefaultArguments` from
`wartremoverWarnings` and re-run `Lint/ratchetsWarnings`; `scala_warnings check` then exits 1 with the old `wart-default-arguments` rows as
falls to record (its `limit` row stays, so the kind simply has no rows), and `python3 -m ratchets.scala_warnings update` drops them. The two new kinds
are new rows of `quality_ratchet`: its first `update` after the bump freezes today's sites, and they only fall. A kind new to an existing
baseline (the two `limit` rows and its first rows in one `update`) needs no trailer and no separate baseline file: a kind the old baseline held
no `limit` row of is opted in by the change that adds one (v0.51.1; before it, `update` refused "newkind a.scala raised <=0 -> 2").
**scalac reports one warning per source position**, so dropping `Wart.Null` / `Wart.DefaultArguments` can UNMASK another wart at the same
site (`Wart.Var`, `Wart.Any`) that the dropped one was hiding: the first `ratchetsWarnings` run after the drop may show new rows. Freeze them
in the same commit (`scala_warnings update`) rather than finding them one push later.

### `suppress-warnings` (`WarningSuppressions`)

One more per-source Scala kind, beside the rules above but over every MAIN AND TEST source (as `list-empty` does; scanned floor
`suppress-warnings-sources`), limit 0, one row `suppress-warnings <path> <count>` a source. It counts every `@SuppressWarnings(...)` and `@nowarn`
annotation, bare or qualified (`@scala.annotation.nowarn`), on a class, a def, a val or an expression (`(e: @nowarn)`) (the repo owner,
2026-12-25: `@SuppressWarnings` is refused outright). A comment, a string and the `import scala.annotation.nowarn` never count. `@nowarn` is the
same kind, not its own: it silences the same thing, a compiler warning at its site, so one row holds both and one table answers for both.
Java sources are not read (the rules parse Scala with scalameta). Each `--explain` line names the remedy: fix the warning, or keep it as a dated
row, with its reason, of the `scala-warnings-exceptions` table (above), or, for an annotation a fatal-warnings compile needs, of the
`suppress-warnings-exceptions` table (next paragraph).

`suppress-warnings-exceptions` (default none) names a second exception table of the JVM quality rows, for this kind alone. Some annotations
silence a warning that the consumer's `-Werror` turns into a main-compile error, so neither removing them nor `scala-warnings-exceptions`
(whose rows its Lint compile counts) can cover them: a deliberate catch of `Throwable` (`@nowarn("id=E235")`), unused imports in a
compatibility copy that must import both an old and a new package. Register it with a `table` row (`trailers=Design:suppress-warnings;limited=yes`,
and `key.suppress-warnings=source`), a `table-language` row and the `setting` row; `drift-exempt` it if the baselines directory holds it. A row is
`suppress-warnings<TAB><file><TAB><added YYYY-MM-DD><TAB><why><TAB><limit>`, the limit the file's annotation count. More annotations than the
limit is refused, fewer is stale until the limit is lowered, none left until the row is struck; the why is linted like every table's (role-led,
specific, no generic phrase) by `tables check`, and the rows are listed in the weekly table report with the other tables'. Use it only for an
annotation a fatal-warnings compile needs; anything else is fixed, or goes to `scala-warnings-exceptions`. A file the baseline and this table both
hold is refused (frozen or exempted, never both).

Migration: the kind is new rows of `quality_ratchet`, so the first `update` after the bump freezes every annotation the sources hold today (rows
can rise on that first update only); then cut them, each by fixing the warning or by a reviewed row of the warnings exceptions table.

### `hand-release` (`HandReleases`, opt-in)

A resource released by hand where a closure should own the release. Off unless `measure-rules.tsv` holds the row
`opt-in<TAB>hand-release<TAB><why>`; without it no `hand-release` row, limit or scanned count is written. Over every MAIN AND TEST Scala source
(scanned floor `hand-release-sources`), braces or indentation, limit 0, one row `hand-release <path> <count>` a source, the count of its
`finally` blocks (one a block, however many it releases) that call `close`, `shutdown`, `shutdownNow`, `terminate`, `stop`, `unbind`,
`disconnect` or `destroy` on a value the method itself made: a `val` or `var` of a statement before the `try` (in an outer block of the method
too, and in the body of an anonymous class such as a test's `new Fixture`), or a lambda's, `case`'s or `for`'s binding over what a call in the
same expression made (`Option(open()).foreach { r => ... }`). The receiver is followed by the name it starts from (`r.server.stop()`,
`r.foreach(_.close())`, `Seq(r, s).foreach(_.close())`).

The fix is `Using.resource`, `Using.Manager`, or a `withX { x => ... }` loan built on them (a `given Releasable[X]` for a type that is no
`AutoCloseable`). A hand-written loan (`val r = open(); try use(r) finally r.close()`) counts too: `Using.resource` is that loan. A release that
must stay by hand is a dated row of the consumer's exception table.

Not counted: a `finally` that releases nothing (a counter, a lock's `unlock`, a flag, a span's `end`); the release of a parameter, of a field
(a `close()` or `afterAll` releasing its class's own) or of an outer method's value; words in strings and comments; `Using` itself. Not seen: a
release through a helper (`stop(server)`, `closeQuietly(s)`) or under another name (`cancel`, `release`), and a release outside a `finally`.
The rule reads no types, so a `stop` of something that is no resource (a timer's sample) counts. `vendor/` and `project/` are not read, as by
the other source rules.

### `implicit-use` (`ImplicitUses`, opt-in)

What the compiler passes, adds or converts unseen in code of the repository's own. Off unless `measure-rules.tsv` holds the row
`opt-in<TAB>implicit-use<TAB><why>`; without it no `implicit-use` row, limit or scanned count is written. Over every MAIN AND TEST `.scala` source
(scanned floor `implicit-use-sources`; templates are not read), limit 0, one row `implicit-use <path> <count>` a source. One hit each:

| what is written | instead |
|---|---|
| a `using` or `implicit` parameter clause of a def, class, trait, enum case, extension or given (also `given [A] => (x: T) => ...`), once a clause | an ordinary parameter |
| a context bound, once a bound (`[A: X: Y]` and `[A: {X, Y}]` are two) | an ordinary parameter, `order: Ordering[A]` |
| an `Ordering` that is given: a `given`, or an implicit val, def or object | a plain val, named at the sort |
| an implicit conversion: a `given Conversion[A, B]`, or an `implicit def` of one explicit parameter | the conversion, called by name |
| a context function type `?=>`, and a context lambda | a plain function |
| an `implicit class` | an `extension` |

An ALLOWED type is matched by its last name, qualifier and type arguments ignored: `ExecutionContext`, `ExecutionContextExecutor`, `ClassTag`,
`TypeTest`, `ValueOf`, `NotGiven`, `=:=`, `<:<`, `Mirror`'s `ProductOf` / `SumOf` / `Of`, `CanEqual`, `Quotes`, `Type`, ScalaTest's `Position` and
`Prettifier`, `Materializer`, Play's `Request`, `RequestHeader` and `Messages`. A repository adds the types its own libraries demand as rows
`implicit-allowed<TAB><Type><TAB><why>`. A clause holding only allowed types, a bound of one and a context function over only such types do not
count; a clause mixing an allowed and another type counts once.

A `given` (or implicit definition) of `CanEqual` or of a JSON codec (`Format`, `OFormat`, `Reads`, `Writes`, `OWrites`, `Encoder`, `Decoder`,
`Codec`) is not counted in any form: its own clauses and bounds included. The codecs are allowed types too: `[A: Reads]` and `(using Writes[A])` do not count.

Not counted: an `extension` as such, `derives` (`derives CanEqual` too), `summon` / `implicitly`, a call's `(using value)`, a plain given or
implicit value, a lambda's `implicit request =>`, and words in strings and comments. The rule reads no types: an alias of an allowed type needs
its own row, and a type of the repository's own named like an allowed one is allowed.

`await-unsafe` leaves out the sources the effect rules table (`quality/baselines/effect-rules.tsv`) declares adapters: its `adapter` and
`repository` globs, the same ones `mixed` and `effect` already skip. A synchronous adapter over an async driver is the sanctioned blocking
boundary at an IO leaf; blocking in business logic, a controller or an orchestrator is still a row. A per-source rule sees the parsed
text only, not the compiled units, so the `adapter-by-shape` rows (a type implementing a production port and doing IO itself) are NOT read
here: a shape-only adapter in a source no glob names still counts, and the consumer adds the glob (with its reason) or an exception row. The
skip is by declared glob, never by name. Adapter rows covering every production source are refused (nothing would count), and a glob that
matches no source skips nothing.

`loop-query` reads the source alone, so it counts sites to look at, not proven N+1 queries. Not counted: a loop whose receiver (or, for
`ZIO.foreach(x)(f)` / `Future.traverse(x)(f)`, first argument) is visibly one value at most: `Option(...)`, `Some(...)`, `None`, `Left`/`Right`,
`Try(...)`, `.headOption`, `.lastOption`, `.toOption`, `.find(...)`, `.collectFirst(...)`, `.lift(...)`, a one-argument `.get(...)`,
`Option.when`, `ZIO.succeed`/`attempt`/`fromOption`/`fromEither`/`fromTry`, such a value passed through `map`/`filter`/`flatMap`/`orElse`/
`collect`/`flatten`, or a name whose every `val` in the enclosing method has such an initializer. False positives: an Option, Either or ZIO
reached through a parameter, field or method call (its type is not in the source), a name that only looks like a repository, a batch call
inside a loop. False negatives: a `map`/`flatMap` on a collection held in a variable (the source holds no type), every `for` comprehension
(over a collection or a monad: the source cannot tell them apart, and counting each would flag
`for { a <- repo.find(x); b <- repo.get(a) } yield b`), a repository whose type another file declares, a query reached through a method the
lambda calls, and a user type whose `.get(x)` or `.find(x)` returns many rows (read as one value).

### `mutable-sink` (`MutableSinks`, opt-in)

A method's parameter whose job is to be written to, so the method reports into it instead of returning what it found: compute, return the
failures or the findings beside the result, then commit. Off unless `measure-rules.tsv` holds the row `opt-in<TAB>mutable-sink<TAB><why>`; without it no
`mutable-sink` row, limit or scanned count is written. Read from the compiled code of the `--tasty-inputs` modules (scanned floor
`mutable-sink-tasty-files`), over PRODUCTION sources alone, limit 0, one row `mutable-sink <path> <count>` a source, one hit a parameter:

| what the method takes, and does | instead |
|---|---|
| a function answering `Unit` that takes a `Throwable`, called | return the failures beside the result |
| a callback with a type of its own (an alias of, or an opaque type over, a function of ONE argument answering `Unit`), called directly or through an extension method | return what it is told beside the result |
| a collection only ever added to (a mutable buffer, set, queue or builder, a `java.util.Collection`): each use adds, or hands it to another method, and at least one adds | return what it adds |
| a map only ever filled (a mutable map, a `java.util.Map`): each use puts (`put`, `update`, `+=`, `getOrElseUpdate`, `putIfAbsent`, `merge`, `compute`...) or hands it on, and at least one puts | return what it found, for the caller to keep |
| an array changed in place: an element set (`a(i) = x`), or sorted, filled or copied into by `java.util.Arrays`, `System.arraycopy` or `scala.util.Sorting`, whatever else the body reads of it | answer a new array |

Not counted, because the same shape is more often an effect or held state than a report: any other callback (`String => Unit`, a page's
consumer, a pause, a by-name body), a collection or map the body also reads, a `StringBuilder` or a writer (a render helper writing its
text), an array only read, a
`java.util.concurrent` type (a hand-over between threads), and a test source (its doubles record into what they are given). Nor a constructor's
parameter (wiring), an override's (the interface's signature; its abstract member has no body to read), or the receiver of an extension method.

It misses a result reported through a plain `String => Unit`, and a callback passed on uncalled (`errors.foreach(onFailure)`). It counts
a callback that only logs the failure it is given, and one told of a failure the method then throws again. Read by hand on two
applications of about 12,000 TASTy files together (2027-01-02): 33 of 35 hits were reports. The map and array shapes (v0.81.0) added 16
hits on one application (5 arrays changed in place, 11 maps filled, among them a memo handed down and the driver's documents a
helper writes) and none on the other.

### `pass-through` (`PassThroughs`, opt-in)

A value a method takes only to hand it on, unread, to the next method, and that one to the next, until a method deep down reads it:
every method between carries a parameter it has no use for. Off unless `measure-rules.tsv` holds the row
`opt-in<TAB>pass-through<TAB><why>`; without it no `pass-through-*` row, limit or scanned count is written. Read from the compiled code of
every `--tasty-inputs` module at once (a chain crosses modules; scanned floor `pass-through-tasty-files`), over PRODUCTION sources alone.
A FORWARDING FRAME is a parameter whose every use is an argument to another method of the repository; a READING FRAME one the body reads
(a member called on it, a library call, a constructor). A chain starts at a forwarding frame no other hands its value to and follows the
longest way down. Three kinds, each limit 0, today's rows frozen when the kind is turned on, then cut:

| kind | what is counted | row |
|---|---|---|
| `pass-through-type` | a type more methods pass on than read: forwarding frames minus reading frames 20 or more, with a forward ratio (forwarding over both) of 0.6 or more | `pass-through-type <type> <forwarding frames>` |
| `pass-through-context` | a `using` or context-bound parameter, or a clock value (`java.time.Instant`, `LocalDate`), passed through 2 or more forwarding frames | one a source holding a chain's head, its count |
| `pass-through-chain` | any other value passed through 4 or more forwarding frames that do work of their own | one a source holding a chain's head, its count |

A chain of a type `pass-through-type` finds is left to that type's row, and a chain both other kinds catch counts once, as context. A
`pass-through-chain` frame counts only when its method does work of its own: a thin wrapper (the body is one call and no branch) does not
count, nor a frame whose method uses none of its other parameters (the value is then the operation's own subject, not a value carried
beside it). The quality report (`--report`) ranks every production type by forwarding minus reading frames.

A kept case is a dated row of the consumer's JVM exception table with its limit: for a type, the forwarding frames it has when the row is
added, so a new chain of an exempted type still rises past the limit and is refused; a type that reaches the score later is a finding then.
The clock half of `pass-through-context` holds on purpose what the read-once rule makes: the date is read once at the root and passed down.
Cut such a chain by computing what the deep method needs near the root and passing that, or by holding it in the object that reads it;
never by reading the clock again further down.

Read by hand on two applications (2027-01-02, 180 chains judged, real = a context, a service, a sink or a label carried; noise = the
operation's own subject): `pass-through-type` 4 of 4 types real on one and 0 of 1 on the other; `pass-through-chain` 21 and 16 of 30
sampled (the rest carry the subject itself: the text being wrapped, the record being announced); context chains 18 of 19 and 14 of 15
in the earlier sample. It misses a value carried through fewer than 4 working frames, and counts a chain
through a thin wrapper that also does a little work of its own.

### `object-state` and `mutable-signature` (`MutableStates`, opt-in)

Two kinds of mutable state, each off unless `measure-rules.tsv` holds its row (`opt-in<TAB>object-state<TAB><why>`,
`opt-in<TAB>mutable-signature<TAB><why>`). Read from the compiled code of the `--tasty-inputs` modules (scanned floors
`object-state-tasty-files`, `mutable-signature-tasty-files`), over PRODUCTION sources alone, limit 0, one row a source, one hit a field or
a parameter; today's rows are frozen when a kind is turned on, then cut.

| kind | what is counted | not counted |
|---|---|---|
| `object-state` | state the whole JVM shares, in the body of a singleton `object` (top level, or inside other objects): a `var`; a `val` or `lazy val` holding a mutable value (a mutable collection, a java.util collection or map, an atomic, an array, a string builder, a thread-local) that other code can reach (not private) or that the object writes to after building it; any cache | a constant, a `val` of an immutable value, a private lookup table only read, a class's fields (each instance's own), a method's locals, an object inside a method |
| `mutable-signature` | a method or constructor whose parameter or result is a mutable collection (`scala.collection.mutable`, a builder, a java.util collection or map) or an array | an override (its interface's signature, counted there), a synthetic method or a default argument's getter, a program's `main`, a parameter `mutable-sink` counts when that kind is on, a type a `mutable-allowed<TAB><last name><TAB><why>` row names (a library demands it: a driver's document, a scheduler's job data) |

Read by hand on two applications (2027-01-02): `object-state` 5 of 5 and 2 of 3 (the other is a public constant array); `mutable-signature`
30 of 30 sampled and 4 of 6 (the other two convert a library's java list or map at its edge), with `mutable-allowed` rows for the driver's four document types on one and the scheduler's two on the
other (without them, most hits on the first were the driver's document).

### `mutable-field`, `escaping-mutable` and `captured-var` (`MutableFields`, `MutableEscapes`, opt-in)

Three kinds of mutable value used where a value should say it, each off unless `measure-rules.tsv` holds its row
(`opt-in<TAB>mutable-field<TAB><why>`, `opt-in<TAB>escaping-mutable<TAB><why>`, `opt-in<TAB>captured-var<TAB><why>`). Read from the
compiled code of every `--tasty-inputs` module at once (a callback and the field it writes are often in two modules; scanned floors
`<kind>-tasty-files`), over PRODUCTION sources outside the `test-kit-module` modules, limit 0, one row a source; today's rows are frozen
when a kind is turned on, then cut.

CODE THAT RUNS LATER: a closure handed to a Future's combinator, an executor, a scheduler, a timer, a stream stage or a reactive
publisher (on another thread, or after its method returns); to a lazy collection's step (`Iterator` / `View` / `LazyList` `map`,
`takeWhile`...); to an effect (`zio.ZIO`); a `Runnable` / `Callable` / `TimerTask`; and a closure handed to one of the repository's own
methods whose function parameter is run so (handed on to such a call, or used inside such a closure, settled over the repository).
`mutable-field` reads a `Runnable` as later wherever it is handed (a single writer's queue runs it on its own thread); the other two only
a `Runnable` handed to no call (one handed to a writer's queue runs while its caller waits, so what it captures is not shared).

| kind | what is counted | not counted |
|---|---|---|
| `mutable-field` | a class's `var`, or a `val` holding a mutable collection (a mutable collection, a java.util collection or map, an array, a builder), that is SERVICE STATE CHANGED FROM CALLBACKS: written by code reached from code that runs later on another thread (through the methods with a body it calls, a call of an abstract method not fanning out to every implementation), in a class that code never builds; or an ACCUMULATOR: only ever added to (an add, `x = x + y`, `x = x max y`), in a class built inside a method, at least half of whose written fields only grow | a field written only while its object is built or only to fill a memo (`computeIfAbsent`, `getOrElseUpdate`, `putIfAbsent`), a class named as a memo or cache or a test double (`Fake`, `InMemory`, `Stub`, `Recording`, `Mock`, `NoOp`, `Probe`), a Reader, Writer or stream class, a concurrent collection (a hand-over) |
| `escaping-mutable` | a mutable value (as above) a method makes and code that runs later on another thread uses; a map type keyed, or a set type of elements, by a mutable value (its hash moves when it changes: a tripwire, none expected); a case class's field of a mutable type (its equality, hash and copies share it) | a type a `mutable-allowed` row names, a value `mutable-sink` or `mutable-signature` already counts when on (a case class's field is its constructor's parameter) |
| `captured-var` | a method's local `var` used inside code that runs later (on another thread, in a lazy step, in an effect; one hit a var and way), directly or through a local method such a closure calls | a var only used in line (`foreach`, a strict `map`) |

Read by hand on two applications (2027-01-02). `mutable-field`: 52 service-state fields on one (41 of 52 true; the 6 service classes
named as missed by the first cut all found) and 63 accumulators (the first cut's sample 85% true; the 10 the `max` and extension-call
reading added, 9 of 10), 1 accumulator on the other (its callbacks are effects, which the service-state reach does not start from).
`escaping-mutable`: 0 on both once `mutable-signature` counts arrays (the case-class arrays move there; the value captured by later code
the first cut found was handed to a single writer). `captured-var`: 2 of 2 on one (a var a lazy `takeWhile` reads while a later step
writes it), 0 on the other. The service-state reach against the first cut is in the v0.81.0 changelog.

### Every main on a minimal and a maximal consumer (`bin/measure-consumers`)

`bin/test` (so CI) runs every report and measure main (`jvm/consumers/mains.tsv`) as a forked JVM over the library's own code, once as a
minimal consumer (`jvm/consumers/minimal`: only the rows a consumer must have) and once as a maximal one (`jvm/consumers/maximal`: every
optional row and output, but the three controller rows, which need a class with a subtype the library does not have; `ExemptionSlackSpec`
holds that path). A non-zero exit or a stack trace fails (`sbt measureConsumers`, `jvm/consumers.sbt`). A drift check first refuses a
`def main` that is in neither `mains.tsv` nor `excluded-mains.tsv` (left out, with why), and a listed main that is gone. Why: v0.25.2's
`ExemptionSlackReport` threw on a consumer whose rules name no controller, and no CI run had a consumer with an optional row absent.

### Framework profiles

What the measures know of a library (which types are state, which calls reach the world, which calls run a request, what a
quoted SQL body is) lives in data, `jvm/src/main/resources/ratchets/profiles/<name>.tsv`, not in code. The `jdk` profile (the JDK
and the Scala standard library) is always on; a consumer enables the rest with `profile` rows (`profile<TAB>zio,quill<TAB>why`):
`zio quill hikari caffeine prometheus micrometer slf4j scala-logging logback sttp3 sttp4 tapir pekko web3j tron-trident grpc
bitcoin-s aws-sdk auth0 quartz flyway sentry mail xchange resilience4j typesafe-config pureconfig mongo-scala-driver play play-ws
akka play-json`. An unknown profile is an error. A `driver-run` owner may be a glob (`com.mongodb.*MongoCollection`) and its methods may
leave names out (`*,-with*,-get*`: every call but the accessors).
A consumer compiles the library's `jvm/src/main/resources` into the same module as its sources (an
`unmanagedResourceDirectories` entry). The row kinds a profile file may hold are in `ratchets.config.Knowledge`.
`EffectSites` reads `--measure-rules` too, for its profiles.

### `log-interpolated-throwable` (`LogThrowables`)

One more per-source Scala kind, read from the compiled code like `list-append` (the TASTy of the modules `--tasty-inputs` lists, in the
same pass; scanned floor `log-interpolated-throwable-tasty-files`), limit 0, one row `log-interpolated-throwable <path> <count>` a source. It
counts the scala-logging calls (`error`, `warn`, `info`, `debug`, `trace` on a `com.typesafe.scalalogging.Logger`, so a `LazyLogging` or
`StrictLogging` member too) whose message is an `s"..."`, `f"..."` or `raw"..."` interpolation with an argument whose static type is a
`Throwable`. scala-logging's macro rewrites `logger.error(s"x: $e")` to slf4j `error("x: {}", e)`, and slf4j takes a trailing Throwable as THE
EXCEPTION: the line logged reads `x: {}` and the text shows only in the stack trace (measured 2026-12-27 in a consumer: three sites). Fix it with
the cause argument (`logger.error("x", e)`) or the text (`s"x: ${e.getMessage}"`). Only the calls the macro rewrites count: the message alone,
or after a Marker; a call with a cause or with arguments (`error(s"x: $n", e)`, `error(s"x: $e", n)`) keeps its message as it is. Not read:
`LoggerTakingImplicit` (an implicit context), and a module without scala-logging on its classpath reads no hit. Only a receiver that derives from
scala-logging's `Logger` is matched: a plain slf4j `org.slf4j.Logger` call (`logger.error(s"x: $e")`) is not read, so a build that logs through
slf4j alone has no rows of this kind and reads a clean 0. The string it logs is the interpolation as written, with no macro rewrite to a Throwable
argument to lose. A consumer that already runs
`quality_ratchet` gets the kind with the bump: its first `update` records the `limit` row and today's rows, which only fall (no trailer, no
introduction: as for every JVM quality kind, a baseline holding no `limit` row of it opts in with the change that adds one).

### The JS/TS, Swift and Kotlin source rules

Rows of each language's quality baseline (`js_quality`: `node/js-quality/source_rules.js`, `flag_rules.js`, `usage_rules.js`;
`file_quality`: `mobile_source_rules.py`, `mobile_flag_rules.py`, `mobile_usage_rules.py`), each under no admitting trailer unless
`quality-language-unadmitted` says otherwise, limit 0 and one row `<kind> <file> <count>` (`Design:`) but where said. The modules' headers
give every shape and what is not counted; the JS run writes `findings.tsv` (file, line, kind, what).

| kind | JS/TS | Kotlin | Swift | sources |
|---|---|---|---|---|
| `swallowed-error` | yes | yes | yes | production |
| `partial-call` | yes | yes | yes | production |
| `string-id` | yes | yes | yes | production |
| `boolean-parameter` (row per function) | yes | yes | yes | production |
| `default-boolean` | yes | yes | yes | production |
| `magic-duration` | yes | yes | yes | production |
| `suppress-warnings` | yes | yes | yes | main and test |
| `loop-query` (an `await` per element) | yes | no | no | production |
| `hand-json` | yes | yes | no | production |

Sources: JS/TS holds the areas file's production areas. A Swift or Kotlin source is no production one when its path is a
test's (a `src/*test*/` source set, a `...Tests/` or `...TestSupport/` directory, `*Tests.swift`, `*Test.kt`) or debug-only (the
`src/debug/` source set; a Swift file whose whole code, comments and imports aside, is one `#if DEBUG` block with no `#else`).
`parameters` too holds production alone; the older kinds (cognitive, lines, copies) hold every source as before.

`parameters` is one row per function, limit the design rules' `parameters` (`Complexity:`). A Swift or Kotlin `swallowed-error` catch is a
catch-all (Kotlin: Exception, Throwable, RuntimeException, Error, or a sealed exception class of the measured sources), never a catch of
one named expected case.

A baseline recorded before these kinds holds no `limit` row of them: `check` says it does not hold them yet and passes; the consumer's
`update` writes the limit rows and today's rows (no trailer), which then only fall. Once opted in, a push dropping a kind's limit row is
refused. An exception table that should keep such a key names the kinds under its `table` row's `trailers=`.

## Test support (`jvm/test-support/scala`)

Two small ScalaTest helpers a consumer's specs share, in package `ratchets.testsupport`. They are not the measures: they sit outside
`jvm/src/main/scala` (so not in `api-snapshot.txt`, not measured) and a consumer adds the directory to its own test sources, with
ScalaTest on that test classpath:

    Test / unmanagedSourceDirectories += baseDirectory.value.getParentFile / "vendor" / "ratchets" / "jvm" / "test-support" / "scala"

(adjust the path to where the module sits). `jvm/build.sbt` compiles the same directory as test sources, and `jvm/src/test/scala/ratchets/testsupport`
holds their specs.

- `Equivalence.assertEquivalent(inputs, frozen, current, minimum, show)`: a rewrite's proof that it changed nothing. A frozen copy of the old code
  and the new one read every input of a recorded corpus as lines, which must be byte-identical. It first proves the comparison can fail (each
  side's reading of the first input, deliberately broken, must be caught) and refuses an empty corpus, one under `minimum`, one function handed as both
  sides and a corpus whose every reading is the same.
- `ThePoint.thePoint { ... }`: an inline no-op marker for the assertions a test exists to make, which the families measure skips and
  `PointMarkers` holds to one per test case, as its last statement.

## Bumping every consumer (`bin/ratchets-bump`)

One command moves every repository that pins the library to a release: `bin/ratchets-bump [TAG] [--consumers FILE] [--repo NAME ...]
[--owner TEXT] [--land]`. No TAG is the latest release (the highest `vX.Y.Z` of the library's origin; other tags are ignored; the chosen tag is
printed), a TAG is that version; every consumer of the table is covered unless `--repo` narrows it. The tag must exist and the
library's CI for its commit must be green. Per consumer (two at once, each bounded): a worktree from origin/main, the pin moved,
the consumer's parity steps (all of them run; the differences of every step are reported together and stop that consumer), its checks, one commit; only `--land` runs its
`land` rows. A consumer row's optional `owner` names who moves that pin: it is printed, and the row is refused unless the caller
passes `--owner` (or RATCHETS_BUMP_OWNER) with it. One bump per consumer at a time: a lock directory per consumer under
`~/.cache/ratchets-bump/locks/` (pid, host, tag, start, owner) is taken before the worktree and released on every exit; a live one
refuses naming its holder, a dead pid's is reported and taken over. A diff from the pin to the tag that touches only code no consumer gate runs (class `inert` in `consumers/bump-classes.tsv`, first matching row wins, every tracked path must be in a class: `test_bump_paths` is the drift check) skips that consumer's `parity` rows and says so; any `run` path keeps them. A summary table; exit 0 done, 1 a consumer stopped or the tag was refused, 2 could not tell.

The consumers are rows of a LOCAL table (default `~/.config/ratchets/consumers.tsv`), never in this repository:
`consumers/ratchets-bump.example.tsv` is a commented example with placeholder names, `python/ratchets/bump_table.py` documents
every row. The table's `root` rows name the directories scanned for repositories pinning the library (a `vendor/ratchets` path, a
`VENDORED.tsv`, a `.gitmodules` naming the library): a repository that pins it with no row, or a scan that finds none, refuses the
run (exit 2), so no consumer is silently left behind.

## The results artifact (`results.py`, `measured_rows.py`)

What a project's CI measured, for the web page (and anyone else) to read without re-measuring: ONE JSON file per commit, uploaded
by the project's CI as the artifact `ratchets-results-<40-hex sha>` (short retention; 30 days is plenty). Nothing new is measured
to make it, and nothing is counted twice:

- A gate run with `RATCHETS_RESULTS_DIR=<dir>` in its environment records the rows it just judged at `<dir>/<its baseline's path>`
  (`measured_rows.py`: one `# ratchets-rows` header naming the gate, its baseline and exception table, then the rows), for every gate
  on the baseline engine (`py_quality`, `design_check`, `shell_gate`, `js_quality`, `file_quality`, `py_types`, ...). `design_check`
  records every row it measured, the keys its design exemptions table keeps too, and names that table in the header
  (`exceptions=`), as the gates whose engine reads the table do: its engine judges only the rows the table does not keep.
- A JVM build hands in the row files it already exported (sbt `qualityRows` / `couplingRows`) by name, one `--gate` per baseline
  judging them: one rows file may feed several baselines and one exception table several gates; each gate counts only its
  baseline's kinds (the measure's and the table's only when it has no baseline).
- `python3 -m ratchets.results --out ratchets-results.json [--root DIR] [--from-dir DIR] [--gate name=N,baseline=PATH[,rows=FILE][,exceptions=PATH[:PATH...]]]... [--commit SHA]`
  (`exceptions=` takes one table or several joined by `:`, e.g. `exceptions=quality/a.tsv:quality/b.tsv`: `:` is not a comma or `=` of the
  `--gate` spec, needs no shell quoting, and no table path holds one. The tables are one list in the artifact: `exceptions.path` is the
  paths joined by `:`, `exceptions.rows` the merged rows; a key two tables keep is the first table's row, counted once; a table that is
  missing makes the whole `exceptions` source could-not-measure.) Writes the document (exit 0; 2 when no gate was recorded or named, or a file cannot be written). Every count is the engine's
  own: `baseline_ratchet.parse_rows` and `past_rows`, `exemptions.parse`, `reasons.table_limits`.

The schema, `{"schema": "ratchets-results", "version": 3, ...}` (`results.load` refuses another schema or a version it does not know
(1, 2 and 3 are read; version 2 added a gate's `languages`, version 3 a kind's `reported_not_held` and `kept_by_family`); a change to the shape is a new `version`):

    library   the library's version (ratchets.version.VERSION, held equal to this changelog's newest)
    commit    the commit measured (the checkout's HEAD unless --commit)
    gates[]   name; languages (the registry's `table-language` row for its baseline; [] when it declares none);
              baseline, exceptions, measured: {path, state, reason}  (state read / measured / could-not-measure);
              exceptions.rows: {kind: [{key, added, why, limit}]}, the whole table (a table several gates share is whole in each)
              scanned: {name: N}, the measure's `scanned` rows (its vacuity evidence)
              kinds: {kind: {limit, measured: {rows, total}, past_limit: [{key, value}], reported_not_held: [{key, value}],
                             kept_by_family: [root], frozen: [{key, value}], exceptions: [{key, added, why, limit}]}}

`measured` counts the rows the measure emitted: a JVM build's row files hold every class or method, most Python and JS gates emit only
the rows past a limit (their `measured` then equals `past_limit`).

COULD NOT MEASURE IS A VALUE, never 0: a gate whose rows are missing or malformed is `measured.state: could-not-measure` with the
reason, and its kinds' `measured` and `past_limit` are null, not 0 or `[]` (a kind with no limit row is a frozen kind: every row measured is past its limit, so `past_limit` lists them all; `ce` is held to the coupling measure's `new-package-ce` limit row).
NOT MEASURED IN THIS RUN is the same third answer for a kind: where the baseline freezes rows past the kind's limit (all of them for a kind with no
limit row) and the run's measure emitted none of the kind (a mutation or coverage measure that only runs on a schedule), `past_limit` and
`reported_not_held` are null, and the web page shows `not measured in this run (N frozen)` with the frozen count kept, never 0 remaining. A kind with
frozen rows and measured rows, or with nothing frozen and nothing measured (a real 0), is unchanged.
`frozen` is every baseline row of the kind, `exceptions` every exception-table row; `past_limit` every measured row above the
kind's limit INSIDE the gate's held scope, held by the baseline or an exception or not (a gate's violations are `past_limit` rows neither holds, or rows past
their frozen value). A file-level language registered with `held-prefix` / `held-contains` / `held-suffix` reads files it does not hold (its tests):
their rows past the limit are `reported_not_held` (null when unmeasured; [] where the gate holds every row it reads), never in `past_limit`, so never remaining, and
shown on the page as their own figure. `kept_by_family` is, for a family component kind (`family-bypass`, `family-clones`, `family-concepts`, `family-drift`,
`family-over-limit`), the family roots a kept `family` exception row keeps (`family_rows.left_to_table`, the gate's own rule: while the family's score is within
the row's limit); [] for any other kind.

A consumer's CI adds one step after its gate step (`if: always()`, so a refused gate still reports what it measured):

    - name: Ratchets results
      if: always()
      run: PYTHONPATH=vendor/ratchets/python python3 -B -m ratchets.results --out ratchets-results.json --from-dir "$RATCHETS_RESULTS_DIR"
    - uses: actions/upload-artifact@v4
      if: always()
      with: {name: "ratchets-results-${{ github.sha }}", path: ratchets-results.json, retention-days: 30}

A gate that needs a base commit (for example the Python strict-files rule, which reads the migration base) needs the job's
`actions/checkout` step to use `fetch-depth: 0` and `filter: blob:none` (full history without the blobs), or the base is not there to read.

## The web page (`web/`, `bin/ratchets-web-install`)

A page with one tab per project. Its first section, "per kind", shows for every ratchet kind first REMAINING (rows past the limit that no exception table keeps; frozen rows count: what is still unaddressed; from the CI results' `past_limit`, held rows only, with a kept `family` row keeping its component kinds; beside it "reported, not held": rows past the limit outside the gate's held scope, from `reported_not_held`, never in REMAINING; "not measured" where CI could not tell or ran no gate for the kind, never 0; a kind the commit's results did not measure takes the newest earlier artifact's value, marked "not re-measured since"; a last column NEW counts the remaining rows no baseline freezes either, debt added since the kind was introduced), then two counts side by side, never added together: FROZEN (rows a
baseline holds: grandfathered past a limit, the ratchet only lets them fall; a baseline row at or under its kind's limit is a guard row, listed as held at or under the limit and not counted; a kind with no limit row is a frozen kind, every row counts) and EXCEPTIONS (rows an exception table keeps on purpose,
each with a reason), each now, a day ago and a week ago (the last commit of the main branch at or before that time; a past value shows
only where it differs, a rise in red and a fall in green). Each kind row opens into its programming languages (never "unknown" for a registered table: see "A row's language" below), and a per-language table (each language opening into its kinds; folded at exactly 0 remaining) follows. Each count links to its row list; a key held both ways is counted in both and
marked. The page knows no project: everything comes from a local config and from each repository.

- Needs node 22.18 or newer (it runs the TypeScript natively; no install, no dependencies) and git; `gh` is optional (without it, or not
  logged in, the CI column says so and the committed tables still show).
- Run: `node web/bin/ratchets-web.mjs [--config FILE]`. Tests: `node --test web/test/*.test.ts` (part of `bin/test`).
- Config, `web.tsv` (`--config FILE`, `$RATCHETS_WEB_CONFIG`, else `$XDG_CONFIG_HOME/ratchets/web.tsv`, else `~/.config/ratchets/web.tsv`;
  `web/example/web.tsv` documents it with placeholder names; a `consumers.tsv` beside it is read for its `repo` rows when there is no
  `web.tsv`). Rows `<name><TAB><key><TAB><value>`: per project `path` (required), `branch`, `ci-repo`, `ci-artifact`; for the page, name `*`
  with `port` (8795), `bind` (127.0.0.1), `load-limit` (14), `refresh-minutes` (15), `cache-dir` (else `$XDG_CACHE_HOME/ratchets-web`).
- Discovered per project, at each commit: the project is "on the library" when it holds a `ratchets.tsv` or the library under `vendor/`
  (else its tab says "not on the library"); its tables are the `.tsv` files with a BASELINE / EXCEPTIONS / EXEMPTIONS header under a
  `quality`, `baselines` or `resources` directory or named in the registry (`table` rows, `.tsv`-valued settings); a table is an
  exception table when its rows carry a reason after the key (more cells than a baseline's `kind key value`: `kind key added why`,
  or a coupling exemptions table's `kind pattern exempt owner why`), a baseline otherwise; tracked files are counted by extension.
  Remaining derived from the committed tables counts a baseline's rows past the kind's limit row (every row of a kind with none).
- CI first, committed files second. For a commit the page asks GitHub (the `origin` remote, or `ci-repo`) for the artifact
  `ratchets-results-<40-hex sha>` (`ci-artifact` renames it; `{sha}` is replaced): a zip holding `ratchets-results.json`, the results
  artifact above. Each gate's baseline and exception table found there replace the committed ones (source "CI", with a link to the run),
  and the tab shows a "measured in CI" table: per gate and kind the measured rows and total, the rows past the limit, the limit, the
  library version that measured them; a gate CI could not measure says so with its reason. Tables no gate names stay as committed.
  Otherwise the tab says why, as its own state: no CI run, CI not finished, finished with no artifact, an unreadable artifact (another
  schema version), `gh` unavailable, or an unsupported host (not GitHub); the committed tables show. The page never runs a measure: the
  JVM rows come only from CI.
- A row's language is a fact, never a guess from its name (`web/src/language.ts`): the extension of the file its key names; else what the
  key names in the repository at that commit (`web/src/keyFiles.ts`: an extension-less script's `#!` line, the files under a directory,
  among the languages its table declares); else the language its table declares: the registry's `table-language <path> <Language>[,...]`
  row (a gate's `languages` in a version 2 results document), where a table of one language gives it to every row and a table of
  several gives its first to a key that names no file. A table that holds no code (a boot's timings) declares `measurement`, a category
  of its own. Only a table that declares nothing falls back to the old shape and name inference, and then to `unknown`.
- The ratchets version each project pins, in each tab's header (now, a day ago, a week ago; a change in red) and in an overview tab listing
  every project side by side: a git submodule whose `.gitmodules` url names the library (its gitlink commit, looked up among this checkout's
  release tags), or a vendored copy (the `tag` row of its `VENDORED.tsv`); neither reads "not on the library". Each is counted against the
  library's releases: `v0.16.0 (submodule) — 2 releases behind v0.18.0` (this checkout is fetched with its tags each refresh).
- The local main branch, when it holds commits the remote's lacks and its count differs, shows next to the CI number as
  `local main <short sha>: N` (measured from its committed tables; a stale local main is not shown).
- Refresh every `refresh-minutes` (git runs under `nice -n 19`), at `load-limit` or more of 5-minute load average the round only reads CI's
  results (HTTP; a commit never measured locally shows CI's tables and rows alone, no `git fetch`, no local main) and is retried every 2 minutes (the
  page says "stale since"). The last state of every project is saved to `<cache-dir>/state.json` (atomic, after each project) and shown at once after a
  restart with the time it was measured. Results are cached by (project, commit, page version). "Could not measure" is its own state, per project.
- Run it on another machine: clone the library, write `web.tsv` (copy `web/example/web.tsv`), try `node web/bin/ratchets-web.mjs`, then
  `bin/ratchets-web-install [--ref TAG] [--upgrade] [--label NAME] [--port N] [--config FILE]`: a launchd agent plus a watchdog agent on macOS, a systemd `--user`
  unit (`Restart=always`) plus a watchdog timer on Linux, paths filled from the machine; `--print` shows every file and command without
  writing, `--uninstall` stops and removes the units (the releases stay). The service runs a release, never the working tree: the installer keeps a bare clone
  `$XDG_DATA_HOME/ratchets/web/library.git` (default `~/.local/share/ratchets/web/`; the page reads its release tags from it, `RATCHETS_WEB_LIBRARY`), exports the
  tag (default the latest `v*.*.*`, or `--ref`) with `git archive` into `<tag>/` beside it, repoints `current` at it atomically, and the units name `current`, so a
  branch switch or rebase in this checkout cannot break the running page. `--upgrade` fetches the origin's tags, installs the latest and restarts. The watchdog probes `/healthz` over HTTP every 30 s and restarts after two failed probes.
  The server stops its refresh timer and closes on SIGTERM.

## The report gates (uncovered, surviving mutants, redundant tests)

`uncovered_gate` reads coverage reports, `mutants_gate` mutation reports. Neither runs the tool: the consumer's CI job does (heavy: coverage
compiles with instrumentation and runs every suite, mutation reruns the suite per mutant), then runs the gate over the files it wrote and uploads
the results artifact (`RATCHETS_RESULTS_DIR`) so the web page shows the rows. Rows, per file (key: the path relative to the checkout):

    limit              uncovered | surviving-mutants      0
    uncovered          <file>   its statements (Scala) or lines (Cobertura, lcov) no test ran
    surviving-mutants  <file>   its Survived plus NoCoverage mutants (Killed, Timeout, CompileError, RuntimeError, Ignored are not counted)
    scanned            coverage-files | mutated-files      the files the reports named (a file with none uncovered counts too)

A file with nothing uncovered has no row. `update` records a fall; a row may only fall. A file new to the baseline, or a row raised, lands only in a
commit carrying the registry's trailer (`uncovered-trailer`, default `Coverage:`; `mutants-trailer`, default `Mutation:`), which the consumer
registers with a `trailer` row; a fall needs none. A file right as it stands is a dated row of `uncovered-exceptions` / `mutants-exceptions`
(a registered `table` row, kinds `uncovered` / `surviving-mutants`).

**Wiring coverage (sbt-scoverage).** In the consumer's `project/plugins.sbt`: `addSbtPlugin("org.scoverage" % "sbt-scoverage" % "2.2.0")`. The CI job
runs `sbt coverage test coverageReport` (add `coverageAggregate` for a multi-module build), then the gate. Registry:

    setting  uncovered-reports   target/scala-*/scoverage-report/scoverage.xml */target/scala-*/scoverage-report/scoverage.xml
    setting  uncovered-skip      /target/|/src_managed/                (a regex over the file's path: generated sources are not held)
    setting  uncovered-ignored-calls  trace,debug,info,warn,error   (optional: statements inside logger calls are not counted, see below)
    trailer  Coverage            admits a new or raised uncovered row
    floor    quality/uncovered-baseline.tsv:coverage-files   <N, a little under today's file count>

Three formats are read, told apart by their content: sbt-scoverage's `scoverage.xml` (per-statement, absolute `source` paths; the root's
`statement-count` must equal the statements present, so a report cut short is exit 2), Cobertura XML (scoverage's `cobertura.xml`, coverage.py's
`coverage xml`: lines of hits 0, the class's own `<lines>`, summed per file, resolved against `<sources>`) and lcov (`SF:` / `DA:`). Python and JavaScript
consumers name their `coverage.xml` / `lcov.info` in the same `uncovered-reports` setting. Checked by running sbt-scoverage 2.2.0 (scoverage.xml,
its Cobertura) and coverage.py 7.18 (Cobertura, lcov) over tiny projects (the library's fixtures); a JavaScript tool's lcov was not run here.

**Wiring mutation (stryker4s).** In `project/plugins.sbt`: `addSbtPlugin("io.stryker-mutator" % "sbt-stryker4s" % "0.16.1")`, and a `stryker4s.conf`
with `stryker4s { reporters: ["console", "json"] }` (the default reporters write HTML only, which the gate cannot read). The CI job runs `sbt stryker`
(wipe `target/stryker4s-report` first: every run adds a timestamped directory), then the gate. Registry:

    setting  mutants-reports     target/stryker4s-report/*/report.json
    trailer  Mutation            admits a new or raised surviving-mutants row
    floor    quality/mutants-baseline.tsv:mutated-files   <N>

The report is the mutation-testing-elements schema (`schemaVersion` "2": `files` keyed by path under `projectRoot`, each with `mutants[].status`), so
StrykerJS's JSON report is meant to read the same way (not run here: only stryker4s 0.16.1 was). A report with a `Pending` mutant, an unknown status, no `files` object or no JSON is exit 2.

**Wiring mutation (PIT, Kotlin and Java).** PIT writes `mutations.xml` (`outputFormats = XML`), which `pit_report` turns into the
same report:

    python3 -m ratchets.pit_report [--log-call=a/b/FileKt::function]... <checkout> <out.json> <mutations.xml>=<source root>[=<classes root>] ...

Each source root and classes root is relative to the checkout (one pair per report); the reports and `out.json` to the working
directory. Name `out.json` in `mutants-reports`. PIT's statuses keep their meaning; TIMED_OUT is Timeout, detected as in the JS
reports; MEMORY_ERROR and RUN_ERROR are RuntimeError, which the gate does not count and whose total it prints. Every mutant of a
class copied from an inline function (`$$inlined$`) is left out. A mutant of the following that survives or has no coverage is
Ignored (one a test killed stays Killed):

- a removed `kotlin.jvm.internal.Intrinsics` null check or `ResultKt.throwOnFailure`, which the compiler writes;
- a removed call `--log-call` names, as the XML writes it after `removed call to `. None by default; name only what logs below
  ERROR (the same idea as the StrykerJS ignorer's `noiseLogReceivers`);
- with a classes root (the directory of `.class` files by package that PIT mutated: keep it from the mutation run), judged from
  the bytecode by PIT's `<index>`: a return-value mutant whose returned value is the constant `kotlin.Unit.INSTANCE` on every
  path, and a negated `call; dup; <COROUTINE_SUSPENDED>; if_acmp`, the comparison the compiler writes after a suspending call.
  The second is not equivalent, only compiler-written. A returned marker, variable or call result stays counted, as does any
  value that cannot be traced. Without a classes root both kinds stay counted.

Exit 2: a report that cannot be converted (unreadable XML, an unknown status, no mutant, a mutated file under no source root, or
classes that are not the report's: a class or method missing, another instruction or line at the index).

**Wiring mutation (StrykerJS).** `node/stryker/ignore_logs.mjs` is an ignorer that leaves log calls below ERROR unmutated: a bare
`log(...)`, and `log` / `info` / `debug` / `warn` / `trace` of a receiver named in `noiseLogReceivers`, as a value or as a whole
statement. It imports nothing, so it loads from the vendored directory; in `stryker.config.json` (the path is relative to where
Stryker runs: `../vendor/...` from a workspace):

    "plugins": ["@stryker-mutator/vitest-runner", "./vendor/ratchets/node/stryker/ignore_logs.mjs"],
    "ignorers": ["noise"],
    "noiseLogReceivers": ["console"]

**Redundant tests (`redundant_tests_gate`, opt-in; unset, nothing changes).** The same mutation report says which test killed which mutant
(`testFiles` names every test; each mutant has `coveredBy` and `killedBy` lists of test ids; stryker4s 0.16.1 writes both, checked on the fixture).
`python3 -m ratchets.redundant_tests_gate report` lists, from it, the tests that add no strength, each with the mutants it kills so a person can check:

- REDUNDANT: every mutant the test kills is also killed by another test, so deleting that one test kills no fewer mutants.
- GROUPS: tests redundant alone but not together (two tests killing the same mutant, nothing else does). Reported as "one of A, B is redundant":
  any ONE can go, never all (a mutant is listed that the rest must keep). Naming both as deletable would lose that mutant.
- ZERO KILLS: tests that kill no mutant (with how many they cover; covering some and killing none means their asserts bite nothing here).

`check|update` freeze the count per TEST FILE (a file's redundant tests, group members and zero-kill tests included; a row only falls; a new or raised
row needs the `Redundant:` trailer), registry `setting redundant-tests-reports <globs>` and `-baseline`, `-exceptions`, `-trailer`, `-skip`, `floor
quality/redundant-tests-baseline.tsv:test-files <N>`. Could not measure (exit 2, never "no redundant tests"): a Killed mutant without `killedBy`, a test id
`testFiles` does not name, no `testFiles`, no killed mutant, and a report in which no mutant has two killers: a runner that stops at the first failing test
lists one killer per mutant, so a test that would also have killed it looks unique (StrykerJS: `disableBail: true`; stryker4s's real fixture has one test, so
it cannot say, and the cases are built in its shape). A count falls when a duplicate is removed and may rise when a new test repeats another's kills.

**Statements inside calls (`uncovered-ignored-calls`, scoverage.xml only).** A logger call's message and arguments are statements no test
should have to run, and scoverage's XML names a statement by its `start`/`end` offsets and no symbol, so the exemption is read from the source.
Set `uncovered-ignored-calls` to method names (comma or space separated, e.g. `trace,debug,info,warn,error`; unset, the default, changes nothing).
An uncovered statement is then not counted when its span lies wholly inside a call `<receiver>.<name>(...)` with <name> in the set: from the
start of the receiver chain (`logger`, `this.logger`, `a.b.c`: identifiers and dots) to the closing paren, so the call's own statement and
those of its arguments, over any number of lines, with nested parens, and parens in strings (also `s"${...}"` and triple-quoted), characters
and comments ignored. Not matched: a statement only partly inside, or after the closing paren; a method merely named alike (`warning`,
`errorCount`); a bare `warn(...)` without a receiver; a receiver that is itself a call (`getLogger().warn(`). The offsets are half-open
and count UTF-16 code units of the decoded UTF-8 source (checked against the source sbt-scoverage 2.2.0's report was written for; astral
characters counting two is inferred from scalac's char arrays, not measured). The run prints `uncovered: ignored N statements inside logger
calls (...)`, never silently. Could not measure (exit 2): a source file that cannot be read, or a report with no offsets for its uncovered
statements (Cobertura, lcov) while the setting is set.

**Could not measure (exit 2, never 0).** No `*-reports` setting, no file matching it, an unreadable, cut-short or unfinished report, a run whose
reports name no file (or all of them skipped), fewer files than the `floor` row. Where several reports name one file (a module's report beside an
aggregate, an older run's directory beside a newer) the newest report by modification time wins. Settings: `<prefix>-reports`, `-baseline`,
`-exceptions`, `-trailer`, `-skip` for `uncovered` and `mutants`, and `uncovered-ignored-calls` for `uncovered` alone.

## The hotspot report (`hotspots.py`)

`python3 -m ratchets.hotspots --files <files.tsv> [--root .] [--since "90 days ago"] [--rev HEAD] [--top 15] [--pairs 10] [--min-shared 5]
[--max-commit-files 40] [--min-sources 1] [--pathspec <git pathspec>]...` prints a markdown report (never a gate): the sources ranked by
relative churn (lines added + deleted since `--since` over lines today) x cognitive complexity, and the pairs in different directories changed
together in at least `--min-shared` commits. `<files.tsv>` is `path<TAB>lines<TAB>cognitive` per source (the caller's measure writes it; the
module only reads it); `--pathspec` limits `git log` to where the sources live; a changed path that is no row of the table is never counted.
Exit 0 the report, 2 could not measure (table unreadable, malformed or under `--min-sources` rows, git failed, or no commit in the window
changed a source: a shallow clone ranks nothing).

## The frozen-rows warning (`frozen_rows_warn.py`)

`python3 -m ratchets.frozen_rows_warn --baseline [LABEL=]<glob> [--baseline ...] [--range A..B]... [--root .] [--exclude <file name>]...
[--exclude-kind <kind>]... [--any-number] [--min-rows 1] [--advice <text>] [--unreadable-exit 2]` warns, for a pushed range, of every frozen
baseline row whose source file the range changed and whose value did not fall (a row's files are the paths its key names: `<path>`,
`<path>:<member>`, `<path>|<path>`). It never refuses: exit 0 whatever it finds, and no `--range` says nothing. `--baseline` is a glob
over the tracked paths (`quality/baselines/*.tsv`) or a path, read at the range's base and head as `kind<TAB>key<TAB>value` rows
(`limit` rows and non-numeric values are no frozen rows; decimals count only with `--any-number`); a metric prints as `<file name> <kind>`,
or `LABEL <kind>` with `LABEL=<glob>` (an empty label prints the bare kind); `--exclude` skips a baseline by file name, `--exclude-kind` a
kind; `--advice` replaces the advice in the first line. The vacuity floor is `--min-rows`: fewer frozen rows at the base (baselines not
found) or an unreadable range or baseline is "could not check", exit `--unreadable-exit` (default 2), with the reason on stderr.

## Changelog

### v0.83.0

- The web page carries an unmeasured kind from an older results artifact into the gate that holds it now, told by its baseline
  and kind. A measure workflow that recorded the gate under another name left the kind "not measured" and counted its frozen
  rows twice.
- BREAKING: none (a displayed figure changes).

### v0.82.0

- Web page: a "new" column beside remaining, frozen and exceptions: the remaining rows no baseline freezes either, i.e. debt added since a
  kind was introduced (normally 0, as the gates refuse it). "Not measured" where only committed tables are known.
- Web page: a kind a commit's results did not measure (a measure that runs on a schedule, or a gate that could not tell) now takes the value
  of the newest earlier results artifact of the branch that did (a measure workflow's `ratchets-results-<measure>-<sha>` too, the last 30 of each name),
  marked "not re-measured since <sha, date>". A kind none of them measured stays "not measured", never 0. Before, it dropped out of the
  remaining totals.
- API, web page only: `CiSource` gains `artifacts` and `document`.

### v0.81.0

- NEW, opt-in: the Scala kinds `mutable-field` (service state changed from callbacks, and accumulators), `escaping-mutable` (a mutable
  value captured by code that runs later, used as a map key or set element, or held in a case class) and `captured-var` (a local var
  code that runs later uses) (`MutableFields`, `MutableEscapes`), read from the TASTy inputs of every module at once, production sources
  outside the test-kit modules, limit 0 (above). Turn each on with its `opt-in` row, then `update` the quality baseline: today's rows are
  frozen and only fall. Without the rows nothing changes.
- `mutable-sink` counts two more shapes: a map the method only fills (a memo handed down, `getOrElseUpdate` / `update` / `put` / `+=`),
  and an array it changes in place (an element set, `Arrays.sort` / `fill`, `System.arraycopy`'s target). A repository with the kind on
  sees the new hits at the bump: fix them, or re-freeze with `update`.
- `mutable-signature` counts an array as a parameter or result (not a program's `main`). The same holds at the bump.
- API, new: `ratchets.config.OptInKind.MutableField`, `OptInKind.EscapingMutable`, `OptInKind.CapturedVar`.

The service-state reach of `mutable-field`, against the first cut (one application, its hits read by hand; the "sampled" columns are the
first cut's 30 judged fields; the 6 named classes are service state the first cut missed):


| reach | hits | true | sampled true kept | sampled false kept | 6 named classes |
|---|---|---|---|---|---|
| every callee, every override's implementations, vars and vals | 28 | 78% | 11 of 11 | 19 of 19 | 0 of 6 |
| methods with a body, `Runnable`s anywhere, vars only | 39 | 31 of 39 (79%) | 8 of 8 vars | 3 of 19 | 4 of 6 |
| methods with a body, `Runnable`s anywhere, vars and mutable vals (shipped) | 52 | 41 of 52 (79%) | 11 of 11 | 6 of 19 | 6 of 6 |

### v0.80.0

- NEW, opt-in: the Scala kinds `object-state` (a singleton object's mutable state) and `mutable-signature` (a mutable collection in a
  method's or constructor's signature) (`MutableStates`), production sources, read from the TASTy inputs, limit 0 (above). Turn each on
  with its `measure-rules.tsv` row `opt-in<TAB>object-state<TAB>why` / `opt-in<TAB>mutable-signature<TAB>why`, add
  `mutable-allowed<TAB>Type<TAB>why` rows for the mutable types your libraries demand in a signature, then `update` the quality
  baseline: today's rows are frozen and only fall. Without the rows nothing changes.
- FIX `pass-through-*`: the methods of two anonymous classes (or two local classes) of one scope were read as one method, so their
  parameters' uses merged and which one won depended on the order of reading. Each is its own method now; a repository measured
  with v0.79.0 may see a chain or two move at the bump.
- API, new: `ratchets.quality.MutableStates`, `ratchets.config.OptInKind.ObjectState`, `ratchets.config.OptInKind.MutableSignature`.

BREAKING: `MeasureRules` takes a last, defaulted `mutableAllowed`; only code that takes the case class apart positionally changes.
Consumers' tables and rows are unchanged.

### v0.79.0

- NEW, opt-in: the Scala kinds `pass-through-type`, `pass-through-context` and `pass-through-chain` (`PassThroughs`): values a method
  passes on unread to the next method; production sources, read from the TASTy inputs of every module at once, limit 0 (above,
  "`pass-through`"), and a per-type ranking in the quality report. Turn them on with the `measure-rules.tsv` row
  `opt-in<TAB>pass-through<TAB>why`, then `update` the quality baseline: today's rows are frozen and only fall. Without the row nothing
  changes. A kept case is a dated row of the JVM exception table with its limit.
- API, new: `ratchets.quality.PassThroughs`, `ratchets.config.OptInKind.PassThrough`.

### v0.78.0

- NEW, opt-in: the Scala kind `mutable-sink` (`MutableSinks`): a method's parameter it reports into instead of returning (a called failure
  callback, a called callback with a type of its own, a collection only ever added to); production sources, read from the TASTy inputs,
  limit 0 (above, "`mutable-sink`"). Turn it on with the `measure-rules.tsv` row `opt-in<TAB>mutable-sink<TAB>why`, then `update` the quality
  baseline: today's rows are frozen and only fall. Without the row nothing changes.
- API, new: `ratchets.quality.MutableSinks`, `ratchets.config.OptInKind.MutableSink`.

### v0.77.0

- NEW, opt-in: the Scala kind `implicit-use` (`ImplicitUses`): implicit parameter clauses, context bounds, `Ordering` givens,
  implicit conversions, context functions and implicit classes; main and test sources, limit 0 (above, "`implicit-use`"). Turn it
  on with the `measure-rules.tsv` row `opt-in<TAB>implicit-use<TAB>why`, add `implicit-allowed<TAB>Type<TAB>why` rows for the types
  your libraries demand, then `update` the quality baseline: today's rows are frozen and only fall. Without the row nothing changes.
- API, new: `ratchets.quality.ImplicitUses`, `ratchets.config.OptInKind.ImplicitUse`.

BREAKING: `MeasureRules` takes a last, defaulted `implicitAllowed`, and `SourceHits.in` is generic in what it reads; only code
that takes the case class apart positionally, or passes `in` as a function value, changes. Consumers' tables and rows are unchanged.

### v0.76.0

- `pit_report` takes the compiled classes of a report (`<mutations.xml>=<source root>=<classes root>`) and marks two more
  kinds Ignored when no test killed them, read from the bytecode by PIT's `<index>`: a return-value mutant returning the
  constant `kotlin.Unit.INSTANCE`, and the negated comparison with `COROUTINE_SUSPENDED` after a suspending call. Without a
  classes root nothing changes.
- `pit_report --log-call=<callee>`: a removed call to a named below-ERROR log function is Ignored. Off by default.
- `mutants_gate` prints the total of RuntimeError mutants, which it never counted. No verdict changes.
- A project with rows for ignored mutants records the fall with `mutants_gate update`.

BREAKING: `pit_report.pairs_of` is gone (`report_named` names one report).

### v0.75.0

- NEW, opt-in: the Scala kind `hand-release` (`HandReleases`), a `finally` releasing by hand a resource its method made, where
  `Using.resource` or a loan should own it; main and test sources, limit 0 (above, "`hand-release`"). Turn it on with the
  `measure-rules.tsv` row `opt-in<TAB>hand-release<TAB><why>`, then `update` the quality baseline: today's rows are frozen and
  only fall. Without the row nothing changes.
- API, new: `ratchets.config.OptInKind`, `ratchets.quality.HandReleases`.

BREAKING: `MeasureRules` takes a last, defaulted `optIns`; only code that takes the case class apart positionally (a pattern
match, `productElement`) changes. Consumers' tables and rows are unchanged.

### v0.74.0

- JS/TS design `state`: a variable of a `.svelte` file's instance `<script>` is each component instance's, no module state
  (before, every one a function wrote counted). A module script's (`<script module>`, `context="module"`) and a `.svelte.js` /
  `.svelte.ts` module's still count, and a module script's variable an instance script writes at its own top level now
  counts too.
- JS/TS design `effect` (and `mixed`, `import-io`): `node:net`'s `isIP` / `isIPv4` / `isIPv6` are no network, imported by
  name or read off the whole module; `connect`, `createServer` and a module passed on are as before.
- JS/TS design `mixed`: reading a plain constant (a regex, a string, a number) another module exports is no call into it, so
  an adapter's constant makes no effect; its functions, its objects and the module passed on still do.
- JS/TS `hand-json`: a read handed to a `.then` callback that takes it as `unknown` is no finding, as one held as `unknown`.
- JS/TS design `optional-boolean`: a union of values that takes a boolean (`string | number | boolean | null`) is no
  three-state flag; only `boolean` with `null` / `undefined` is.
- Kotlin `partial-call`: in a file importing `kotlinx.coroutines.flow.first`, `.first()` no longer counts (a Flow's
  suspends until a value); that file's collection `.first()` is not told apart.
- Kotlin `boolean-parameter` / `default-boolean`: a defaulted `val` / `var` of a `@Serializable` class's constructor is data
  (the default tolerates a missing JSON field).

BREAKING: none; on the bump, run the design gate's and the language gates' `update` to record what fell. `state` may rise by a
module script's variable only an instance script's top level writes.

### v0.73.0

- JS/TS design `import-io`: loading a module is no IO at import, by `require(..)` as by `import`; a call through an effectful
  module's binding (`readFileSync(..)`, `fs.writeFileSync(..)`, `require('node:fs').statSync(..)`) as a file loads counts
  once each, in both forms (before, only the `require` counted, once). A file's `import-io` may fall or rise.
- Swift and Kotlin: a value after an argument label, a comma, `<` or `->` (`from: Data(contentsOf: url)`, `else -> File(p)`)
  is read as a use, not a declared type: its effect counts, and so does the call into its type's file. Effect rows may rise.

BREAKING: none; on the bump, run the design gate's `update` and read what rose.
### v0.72.0

- JS/TS report: a checkout `git ls-files` cannot read refuses the run (it was read as "no checkout", measuring every file under the
  area paths); a file neither JavaScript reading parses is said with the module reading's error too.
- The web page: a cache entry, saved state, results artifact or `gh` answer is typed only when every field was looked at, the
  field named otherwise; a failure it handles (unreadable cache or state, tags or releases not fetched, a git read that fails)
  is logged with its cause; a `web.tsv` that cannot be read stops the start instead of reading as absent.
- The library's own JS/TS baseline holds every source-rule kind, with no row. The node scripts check the shape of what they read
  (jscpd's and dependency-cruiser's output, `package.json`, the limits and spans files) and refuse another by name.

BREAKING: none.

### v0.71.1

- Kotlin `partial-call`: `.first("key")`, `.last("key")` and `.single("key")` no longer count: only a call with no argument does. A file
  that held one falls: run `file_quality update` on the bump.

BREAKING: none.

### v0.71.0

- Swift and Kotlin: lizard is given a text it reads as written (`lizard_text`, README "The file-level quality gates"). A Kotlin
  lambda with a parameter (`{ x -> }`) or a function type (`(A) -> B`) no longer swallows the functions below it into one
  `(anonymous)`, or into none; a closure after a comma no longer ends its function early (Swift too); extension functions and
  backticked names with spaces are measured, which lizard skipped altogether. Rows move on the bump:
  run `file_quality update` once. Functions that were hidden now appear, some past a limit (new rows are refused by the
  `quality-language-unadmitted` default: fix them, or record them as a dated exception); `(anonymous)` rows fall.
- `pit_report`: PIT's `mutations.xml` as the mutation report `mutants_gate` reads (README, "Wiring mutation (PIT)").
- `node/stryker/ignore_logs.mjs`: a StrykerJS ignorer for log calls below ERROR, a statement's removal included (README,
  "Wiring mutation (StrykerJS)").

BREAKING: none.

### v0.70.0

- `concept_gate` reads Swift and Kotlin: `concept-languages` takes `swift` and `kotlin`, over the files their `design-source` rows
  hold that ship (`mobile_source_rules.is_production_source`), through the library's own reader (no dependency). SwiftUI views and
  `@Composable` functions are read. Opt-in: a language joining is frozen at what `concept_gate update` measures; add its
  `table-language` names and, for a floor, `concept-files-swift` / `concept-files-kotlin`. BREAKING: none.

### v0.69.0

- JS/TS, Swift and Kotlin get the Scala safety rules: `swallowed-error`, `partial-call`, `string-id`, `boolean-parameter`,
  `default-boolean`, `magic-duration`, `suppress-warnings`, `loop-query` (JS), `hand-json` (JS, Kotlin), and `parameters` for every JS
  area and for Swift and Kotlin (README, "The JS/TS, Swift and Kotlin source rules"). Not breaking on the bump: `check` does not hold a
  kind until the baseline has its `limit` row; run `js_quality update` / `file_quality update` once to opt in.
- The design gate reads a consumer's JS itself when there is no `design-modules js` row but a `quality-language js` row with `areas=`: no
  extractor script in the consumer.
- A `.svelte` file's `<script>` blocks have design facts. A consumer's design gate may find new rows; `design_check update` records them.
- Swift and Kotlin findings keep their line numbers after `import` lines.
- BREAKING: `design_languages.js_modules` takes the checkout's `files` after `git` (the library's own reader needs them). No command changed.

### v0.68.0

- `gate_base`: on a branch other than main, a passed head that does not contain the fork point off `main-ref` no longer bases the range; the fork point does. A branch that took main in after its last pass was judged with main's own commits a second time, and refused on rules main had already passed. The branch's own commits since the fork point are judged again; a pass past the fork point keeps the old rule.

### v0.67.3

- PMD (pmd-core, pmd-scala) 7.30.0 -> 7.31.0, the version both consumers had already moved to; no measure changes.

### v0.67.2

- The measures are about twice as fast on a large consumer (2,300 production sources, 18 cores), every output byte for byte
  the same: `EffectSites` 17 s -> 7 s, `QualityReport` 32 s -> 13 s, `CouplingReport` 23 s -> 13 s. Class files, the
  source rules and the compiled code of the modules are read side by side, and the operand reader no longer walks a list
  for each instruction. `QualityReport` and `CouplingReport` use more cores, and up to the heap they are given.

### v0.67.1

- `CouplingReport` is several times faster on a large consumer (4,400 sources, 217 exemption rows: 125 s -> 26 s), its
  outputs byte for byte the same: an exemption's pattern is compiled once a row instead of at every question, and
  `Coupling.packages` asks whether a class is a root once a class instead of twice an edge.

### v0.67.0

- Partial calls are confirmed against the typed TASTy: a source `.get` row stands only where the compiler shows a `get`
  with no term parameters on an `Option` / `Some`, `Try`, an `Either` projection or `java.util.Optional` (aliases and
  subtypes included). An eta-expanded method named `get` passed as a function (`new X(cache.get)`) is no longer a row. A
  source without TASTy keeps its rows. Rows only ever fall.

### v0.66.0

- The library's own JVM code has no uncovered statement left (33 -> 0, `bin/measure-coverage`): tests for the measures'
  default arguments and fallbacks, and seven unreachable branches deleted (no measure's output changes).

### v0.65.0

- NEW (test support): `jvm/test-support/scala/ratchets/testsupport/` -- `Equivalence.assertEquivalent` (a corpus-wide old-vs-new comparison
  that refuses an empty corpus and renders both sides when lines are only reordered) and `ThePoint.thePoint` (the marker the measures
  recognise by name). Shipped as sources: a consumer adds the directory to its testkit module's `Test / unmanagedSourceDirectories` and
  deletes its own copies.

### v0.64.0

- NEW: `python -m ratchets.frozen_rows_warn`, the push-time warning of frozen baseline rows left in the files a push touched, generic over
  where the baselines live: `--baseline [LABEL=]<glob-or-path>` (repeatable; a registry-driven consumer passes its expanded paths),
  `--exclude <table>` / `--exclude-kind`, `--any-number` for decimal values, `--advice` for the remedy text, `--min-rows` as the
  vacuity floor, and `--unreadable-exit` (default 2, could not measure). A consumer with its own copy can replace it with a thin entry.

### v0.63.0

- NEW: `python -m ratchets.hotspots`, the churn x cognitive-complexity report, generic over where sources live: the caller supplies the
  measured `files.tsv` and a `--pathspec`; `--min-sources` is the floor on the table's rows (exit 2 below it). Measuring stays in each
  consumer's own wrapper. A consumer with its own hotspots script can replace it with a thin entry over this one.

### v0.62.2

- FIX (tests): `MeasureMainsSpec` finds its fixtures through `LibraryTree`, so it runs in a consumer that vendors the library as `vendor/ratchets`
  (it walked up from the working directory for `jvm/src/test`, found nothing there and aborted with `None.get`). `LibraryTreeTest` refuses any
  other working-directory lookup in the test sources. Consumers that run the JVM specs should take this release.

### v0.62.1

- DOCS: `log-interpolated-throwable` reads only calls on a scala-logging `Logger`; a plain slf4j caller logs the interpolated string as written and
  gives no rows. README "Scala warnings": adding a kind is one `scala_warnings update` (it writes `limit <kind> 0` and the kind's rows), because any kind
  with no `limit` row is "could not measure" (exit 2) until then; that first update needs no trailer. Pinned by a test.
- FIX (tests): the web suite's fixture repositories commit unsigned, so a machine that signs commits no longer hangs the node tests.

### v0.62.0

- NEW: the opt-in `redundant_tests_gate` (`report`, `check|update`) and measure kind `redundant-tests`: from the mutation report's `testFiles`, `coveredBy`
  and `killedBy`, the tests whose every kill is also made by another test (deleting one kills no fewer mutants), the groups of tests redundant alone but
  not together ("one of A, B is redundant"), and the tests that kill nothing, each with its mutants. `check|update` freeze a count per test file, only
  falling. Settings `redundant-tests-reports` (unset: nothing changes), `-baseline`, `-exceptions`, `-trailer` (default `Redundant`), `-skip`. A report
  without `killedBy`, without `testFiles`, or from a runner that bails at the first failing test is exit 2. README "Redundant tests".
- New public: `ratchets.redundant_tests` (`analysis_of`, `render`, `Analysis`, `Verdict`, `Test`, `tests_of`, `killers_of`, `components`, `describe`, `ids_in`),
  `ratchets.redundant_tests_gate` (`main`, `read`, `report`).

### v0.61.0

- NEW: the setting `uncovered-ignored-calls` (method names, default none: nothing changes unset). With scoverage reports the uncovered gate
  leaves out the uncovered statements inside a call `<receiver>.<name>(...)` of those names (`trace,debug,info,warn,error` for logger calls),
  found from the statement's start/end offsets in its source, and prints how many ("ignored N statements inside logger calls"). A source it
  cannot read, or a report without offsets, is exit 2. README "Statements inside calls". A consumer's rows only fall.
- New public: `ratchets.call_spans` (`call_spans`, `inside`, `utf16_units` and the lexer helpers), `report_gate.measured`,
  `report_gate.ignored_names`, `report_gate.ignored_in`, `report_gate.inside_calls`, `coverage_report.offsets`.

### v0.60.0

- NEW: the JVM quality kind `log-interpolated-throwable` (`LogThrowables`, README "`log-interpolated-throwable`"): a scala-logging call
  whose message interpolates a Throwable logs `x: {}` and drops the text into the stack trace. Limit 0, a row per source, read from the same
  TASTy as `list-append` in the same pass (`TastyRules`, which `ListAppends` now shares; no behaviour change there). A consumer's first
  `quality_ratchet update` after the bump freezes today's rows; they only fall.
- New public: `ratchets.quality.LogThrowables` (`Levels`, `Interpolators`, `rows`, `explained`).

### v0.59.0

- BREAKING: three design_scopes signatures widen with a defaulted parameter, so every call keeps working: `fresh_introduced`
  (`covers`), `frozen_under` (`covers`) and `introductions` (`measure` is optional, `label` added). No verdict or row changes for the
  design gate.
- NEW: the Scala warnings gate has kinds `infer-union` (-Winfer-union, E225) and `unreasonable-catch` (-Wunreasonable-catch,
  E235), matched on their 3.10.1 message texts; before they read `scalac-other`, so a consumer's `scalac-other` rows for them fall and
  `update` records the two new kinds' rows (an `update` that moves them is a rise the unadmitted rule refuses: introduce them: see "Scala warnings").
  New setting `scala-warnings-introductions`: a one-time, per-kind introduction (README "Scala warnings"), the design gate's
  introductions mechanism with a `kind` row and the `Warnings:` trailer; unset, nothing changes.
- The JVM main sources compile under `-Winfer-union` and `-Wshadow:all` (one union inferred in `Safety.swallowed` is now typed), so a
  consumer compiling them as errors needs neither flag skipped for them. No behaviour change.

### v0.58.1

- BREAKING: none. The JVM main sources compile under `-Wvalue-discard` and `-Wnonunit-statement` (8 deliberate discards are now
  `val _ =`), so a consumer that compiles them inside a module held to those flags as errors no longer needs to exempt the module. No
  behaviour change; rows and verdicts don't change.

### v0.58.0

- BREAKING: none for gates (no verdict changes). Results: a kind whose baseline freezes rows past its limit but whose measure emitted none
  of the kind in this run (a mutation or coverage measure that runs on a schedule) is now "not measured in this run": `past_limit` and
  `reported_not_held` are null, `frozen` is kept (new public `results.not_measured_in_run`). The web view reads it as "not measured in this
  run (N frozen)" with no remaining count, also for documents written by older releases. Before, it read as 0 remaining.
- Clones: a CPD run that ends without calling its report consumer (it abandons a run on a lexing failure) now fails naming the run and
  its sources, instead of returning no clone groups (which read as "no duplication"). The processing-errors refusal is kept.
- DeadCode keeps its guard against superclass loops among class files read from disk (stale outputs after a rename), now tested.
- The library's own JVM sources: uncovered statements 844 -> 33 (tests, and deleted unreachable arms). Rows and verdicts don't change.

### v0.57.0

- BREAKING: none. The library's JVM sources and specs now compile under `-language:strictEquality` (the library's own build sets it), so a
  consumer that builds them inside a module held to that flag no longer needs to exempt the module. The types the measures compare (the
  enums, `ExemptionSlack.Source`, and the case classes `TypeDef`, `Copy`, `Leaf`, `MixedSite`, `Branch`, `Row`, `Hit`, `Port`, `Candidate`,
  `Coverage` and the like) now `derive CanEqual`; they gain only that given. `CouplingLimits.source` (private) takes a
  `using CanEqual[A, A]`, so it is source-compatible for every caller: none is outside the object. Rows and verdicts don't change.

### v0.56.0

- BREAKING: none (additive). New setting `suppress-warnings-exceptions` (default none): a second exception table of the JVM quality rows
  for the `suppress-warnings` kind alone (`<kind> <file> <added> <why> <limit>`, the limit the file's annotation count), for the annotations a
  fatal-warnings compile needs (a deliberate `Throwable` catch, unused imports of a compatibility copy). The engine reads several tables
  (`Spec.exceptions` joined by `:`, as the results artifact already named them); past a row's limit is refused, below it stale, a missing file
  stale, the why linted by `tables check`. No consumer's rows or verdicts move until it sets the setting.

### v0.55.1

The specs and their fixtures now compile under the same strict flags as the main sources (`consumerStrictness`), because a consumer compiles them too. A v0.55.0 fixture had an unused parameter that the library's own build let through, and it failed a consumer's `-Werror` test compile. Rows don't change.

### v0.55.0

- BREAKING: Scala `clock-reads` and `repeat-reads` rows can fall, and roots can MERGE: two or more roots of one weight whose
  whole chain is one callee they share (of that weight) become ONE row at the topmost such callee, keyed by it -- a new key
  that replaces theirs (a consumer, 2026-12-25: a stream's `open`, `watch` and reopen driver were three rows of one pair
  of clock reads made below them; now one row at the method they all call). A root adding a read of its own weighs more
  and keeps its row (the shared pair stays in it too); a chain with one entry point stays at that entry point. Scala
  `repeat-reads` rows can also fall for exclusive lambdas (below); no row's value rises, but a merged row is a new key the
  ratchet sees as new (`update` records it with the falls). An excepted row of a merged root goes stale and its reason
  moves to the callee's key. The effect sites file's `branches` column gains an arm token (`a<call>.<index>`) after a
  place's exclusive lines, skipped by an older reader. API: new
  `ClassReferences.Alternatives` (object, `Arm`, `of`), `MixedSite.Arm`, `MixedSite.Branch.excludes`;
  `ClassReferences.Method`, `SiteBranches.Branch` and `MixedSite.Branch` gain `alternatives` / `arm` (defaulted).
- Fix: a chain's reads were charged at every top root reaching them (each entry point of a shared callee its own row,
  each counting the same reads). They are charged once: the rule is ONE ROW PER CHAIN, at the topmost callee its entry
  points share -- where reading once fixes every entry point -- not once per entry point.
- Fix: reads in two lambdas of one method were always together, which lambda a library call runs being outside the
  bytecode, so an `Either.fold`'s two sides read twice (v0.54.0 named it). Lambdas handed, by order, to ONE call of a
  listed combinator running at most one of them -- `Either` / `Option` / `Try` `fold` (and their subclasses'), a
  `Future`'s two-function `transform` -- are exclusive. Any other call (`map` then `flatMap`, `recover` after a success
  path that may fail) and two calls of one combinator stay together. A match inside one lambda was already exclusive
  (v0.54.0; now pinned). Approximate by order, as `HandedTo` is: a lambda kept in a local and called directly before a
  `fold` reads as one of its arms.
- Not changed: `ClassReferences.HandedTo` still misses a primitive-specialised lambda
  (`scala.runtime.java8.JFunction1$mcZI$sp`): changing it moves what the effect index runs; `Alternatives` reads them.

### v0.54.0

- BREAKING: Scala `repeat-reads` rows can fall (no rise); `clock-reads` rows are unchanged. The effect sites file gains a column
  (`branches`: `method@line=l1 l2`, `;`-joined), read as empty from an older file (no line kept apart, rows as before). `update`
  records the falls. API: `MixedChains.ChainRule.weight` is handed which two reads one run makes both of
  (`(Set[Leaf], Together) => Int`); `MixedEffects.Site` and `MixedSite` gain `branches` (defaulted), new case classes
  `SiteBranches.Branch` (new object `SiteBranches`) and `MixedSite.Branch`; `ClassReferences.Method` gains `exclusive` and `built` (defaulted).
- Fix: two reads of one entry in mutually exclusive branches -- the arms of one `match`, an `if`'s two sides, a switch's cases,
  or the callees and lambdas called or built there -- were one chain reading twice (a consumer, 2026-12-25: 14 of 28 excepted rows
  named arms "one run takes one of"). Two reads now repeat only when one run may make both: each method's control-flow graph
  (jumps, switches, loops' way back, exception handlers) tells which lines' calls never reach each other, and a chain pairs reads
  only through steps that are not such lines, in the innermost method both are in (a lambda's place is the line building it). A
  read after the branch, in a loop taking both sides, or in a `try` and its handler still repeats; so do an `Either.fold`'s two
  lambdas (both built on every run) and reads in two different lambdas of one method otherwise.
- Docs: v0.52.0's entry said its rows only fall; a row can move to a new key (an implementation reached only through a
  polymorphic call roots its own chain, MixedMethodsTest pins it). The entry is corrected. v0.54.0 moves no key: a chain's
  pairs are a subset of every caller's, so no caller falls below a callee.
- Not changed: reads of different rows whose key the bytecode does not resolve (a call's result, a loop's element) still repeat,
  as do a request path and a later worker path the effect rules do not declare a task (`task-armer`).

### v0.53.0

- BREAKING: none (additive). New kind `suppress-warnings` (`WarningSuppressions`; limit 0, a row a source, floor `scanned suppress-warnings-sources`):
  every `@SuppressWarnings` and `@nowarn` annotation in a main or test Scala source, refused outright (the repo owner, 2026-12-25); `@nowarn` shares the
  kind. A consumer's baseline gains the `limit` row and a row a source holding one, and those rows can RISE on its first `update`
  after the bump (frozen, then cut: fix the warning, or add a dated row to `scala-warnings-exceptions`). Java sources are not read.

### v0.52.0

- BREAKING: Scala `clock-reads` and `repeat-reads` rows can fall, and (corrected in v0.54.0) a row can MOVE to a new key: a
  method of 2 or more reads that only a polymorphic call (or a call of another overload) reached was under its caller's row; with
  that edge gone it is a root of its own, its reads charged there and no longer at the caller (a helper both reach is in both
  rows, as any callee shared by two roots is). The effect sites file gains two columns (`polymorphic`,
  the callee overload's `path:line`), read as empty from an older file. `update` records the falls. API: `MixedEffects.Site` and
  `MixedSite` gain `dispatch` and `callee` (defaulted), `ClassReferences.Method` gains `siteDescriptors` (defaulted); new enums
  `MixedEffects.Dispatch` and `MixedSite.Dispatch`.
- Fix: a call dispatching among two or more PRODUCTION implementations (a port, or a type parameter bounded by one) put ONE
  implementation's reads in the caller's chain: the effect index follows the first implementation reaching IO, so a generic store
  calling `codec.encode` charged one codec's clock read to every chain using the store, whichever codec it was built with (a
  consumer, 2026-12-25: 3 -> 37 clock-reads rows after v0.51.0). Such a call now links no implementation; a call through a port
  with ONE production implementation still reaches its reads (v0.51.0's "follows one of them" is withdrawn). The `mixed` measure's
  sites are unchanged.
- Fix: two overloads of one name (`round()`, `round(step)`) were one callee: a call of either reached both methods' reads. A call
  now reaches the overload its descriptor names (bridges resolved by arity); chain frames and row keys stay the measured methods'
  (`Owner.round`, `Owner.round#2`), already one per overload. Two overloads called on one line are two sites.

### v0.51.1

- BREAKING: none (patch: false positives removed). Scala `default-collaborator` no longer counts a default that is no call and whose last
  name carries no role: a constant or enum case selected off a role-named object (`path: String = PaymentClient.DefaultPath`,
  `kind: Programme = ShopClient.Programme`). A role-named member (`Clients.HttpClient`) and every call still count. Rows fall; `update`
  records the fall.
- Fix: a kind new to a baseline (a bump adding the two default kinds) was refused by `update` and the push gate as a rise ("raised <=0 -> N"),
  so a consumer needed a separate baseline file. A kind the old baseline held no `limit` row of, and the new one does, is now opted in: its
  `limit` row and first rows are recorded together, then they only fall.
- Docs: README notes that dropping `Wart.Null` / `Wart.DefaultArguments` can unmask `Var` / `Any` warnings at the same sites (scalac reports one
  warning per position): freeze them in the same commit.

### v0.51.0

- BREAKING: Scala `repeat-reads` and `clock-reads` rows move (no schema change). A call chain's call graph was built from the reads only,
  each through the ONE path the effect index records for a call, picked in a hash order of method names: a call of a service that writes
  and reads was in its caller's chain only when that path happened to end in the read, so renaming a class (no behaviour change) added or
  removed rows (a consumer, 2026-12-25: three rows moved). Now every effect site's call links its unit to the callee's, so a chain reaches
  every read of every method it calls, whatever path was recorded; only the explained example path still depends on that order. Rows can
  rise (a caller now reaching a callee's read) and a callee's row can fold into its new caller root; bump with a fresh baseline.
  A dispatch among two or more PRODUCTION implementations of one method still follows one of them (all of them would charge exclusive
  alternatives as repeats).

### v0.50.0

- BREAKING: none (additive). Two per-source Scala kinds, `default-collaborator` and `default-boolean` (`DefaultArguments`, `SourceRules.Kinds` grows to ten; a
  consumer's baseline gains the two `limit` rows and one row a source holding one, frozen by its first `update`). Of a default argument they count only a
  collaborator (by name: a role-suffixed type or head-chain name, a world call such as `now`, `new` of a non-data class) and a `Boolean`; a data default does
  not. They replace WartRemover's `DefaultArguments` (`wart-default-arguments`, which counts every default): drop that wart, record the fall with `scala_warnings update`.

### v0.49.0

- BREAKING: none (additive). New setting `scala-warnings-exceptions` (default none): the Scala warnings gate's exception table, the shared
  model (`<kind> <file> <added> <why> <limit>`, `exemptions.py`; the same engine path as `shell-exceptions`). A reviewed warning is kept up to its
  limit and out of the baseline instead of frozen; GREW past the limit, refused below it, stale at none, reasons linted. No consumer's
  rows or verdicts move until it sets the setting.

### v0.48.1

- BREAKING: none (counts get correct; no schema change). `ratchetsWarnings` wrote a warning twice when an incremental lint compile made Zinc
  recompile the same source in two cycles (one `throw` counted 2; a file at exactly twice its baseline), so consumers cleaned before each run. A
  warning is now written once per (line, offset, message) within a source: distinct messages on one line, and one message at two places, stay.
  The file still lists the problems Zinc's analysis keeps for sources the compile did not touch, so an incremental run holds no stale or
  missing rows. Re-record a baseline taken from a doubled file: it falls.
### v0.48.0

- BREAKING: `SourceRules.of` gains a second parameter `adapters` with a default (source-compatible); new `SourceRules.Adapters` and `SourceRules.Adapters.of` (counted rows change: `await-unsafe` rows fall). The per-source `await-unsafe` rule no longer counts a site in a source the
  effect rules table declares an adapter (`adapter` / `repository` globs of `quality/baselines/effect-rules.tsv`): the synchronous adapter over
  an async driver is the sanctioned blocking boundary. Business logic, controllers and orchestrators still count; `adapter-by-shape` is not read
  (a per-source rule has no compiled units). Adapter rows covering every production source are refused. A consumer's rows for adapter sources
  fall away on its next `update`.
### v0.47.0

- BREAKING: none (a displayed figure changes; additive schema). Results artifact version 3: `past_limit` counts only rows inside the gate's held scope
  (`held-prefix` / `held-contains` / `held-suffix` of a file-level `quality-language`); rows past the limit outside it are the new `reported_not_held` list
  per kind, shown on the page as "reported, not held" beside REMAINING and never in it (README already said such rows are reported, never gated). A kept
  `family` exception row now keeps its component kinds' rows in REMAINING too (new `kept_by_family`, computed by the gate's `family_rows.left_to_table`;
  the page's committed-table derivation applies the same rule). Versions 1 and 2 are still read (no `reported_not_held`: none; no `kept_by_family`: every
  root a `family` exception row names). API: `results.past_limit` takes the held predicate, `results.kind_result` and `results.gate_result` take the held scope
  and the exception text, `results.exceptions_of` returns the tables' text third. JS/TS held scopes (areas file) and Python markers are not read by the artifact: only file-level languages.
### v0.46.2

- BREAKING: none (a rule counts fewer rows). `loop-query` no longer counts a repository call in a loop over a visibly single value (`Option`, `Some`,
  `.headOption`, `.find(...)`, `.get(k)`, `Try`, `Either`, `ZIO.succeed`, or a val so initialised in the same method); see the rule's README row.
  A consumer's frozen `loop-query` rows can only fall: the change only removes sites and adds none (a consumer's exemption for an Option site becomes stale).
### v0.46.1

- BREAKING: none (addition). `ratchets.results --gate ...,exceptions=` takes several tables joined by `:` (one list in the artifact, a key
  two tables keep counted once, first table's row); results schema unchanged (version 2, `exceptions.path` a string, versions 1 and 2 still read).
  README: a gate that needs a base commit (the Python strict-files rule reads the migration base) needs `actions/checkout` with `fetch-depth: 0`
  and `filter: blob:none` in the job that runs it.
### v0.46.0

- BREAKING: none (additions). The report gates `uncovered_gate` (scoverage.xml, Cobertura XML, lcov: uncovered statements or lines per file) and
  `mutants_gate` (mutation-testing-elements JSON, stryker4s `report.json`: Survived plus NoCoverage mutants per file), each limit 0 and only falling,
  a new or raised row admitted only by the `Coverage:` / `Mutation:` trailer; exit 2 for a missing, unreadable, cut-short or unfinished report, no
  file read, or fewer files than the `floor` row. New settings `uncovered-reports`, `-baseline`, `-exceptions`, `-trailer`, `-skip` and the `mutants-`
  twins (see "The report gates"); new modules `coverage_report`, `mutation_report`, `report_gate`.
### v0.45.0

- NEW, BREAKING: none (additions). `scala_warnings`, the Scala warnings gate: a Scala 3 compile's lint and WartRemover warnings per
  kind (`wart-<name>` for each of WartRemover 3.6.3's Scala 3 warts, `wart-other`, `unused-imports|privates|locals|explicits|implicits|patvars`,
  `value-discard`, `nonunit-statement`, `safe-init`, `scalac-other`) and source file, frozen at today's count and only falling
  (README "Scala warnings"). The export plugin gains `<configuration> / ratchetsWarnings` (Compile and Test on every module;
  `RatchetsExport.warningsIn(config)` adds it to a consumer's `lint` configuration), writing `<module id>[.<configuration>].warnings.tsv`
  (format `ratchets-warnings 1`); a failed compile deletes the file. New settings `scala-warnings-files`, `scala-warnings-baseline`,
  `scala-warnings-trailer`. No consumer's rows or verdicts move: nothing reads the new file until a consumer wires the gate.
### v0.44.0

- BREAKING: none (additive). `QualityReport` writes eight per-source Scala kinds (`SourceRules`, `CatchAlls`, `DurationLiterals`, `LoopQueries`): `catch-all`,
  `impl-suffix`, `magic-duration`, `println`, `await-unsafe`, `raw-sql`, `pool-creation` and `loop-query`, each limit 0, one row a production source,
  with the `scanned source-rule-sources` floor and `--explain` lines (see "The per-source Scala rules"). A consumer's first `update` freezes today's rows;
  a consumer that cannot cut a site (a composition root's `Await`, a command-line `println`, a pool with a verified shutdown path) adds a dated row to its
  exception table. `SafetyRows.perKind` / `perKindExplained` are the shared rows of several per-source kinds (`PortDecorators` uses them too).

### v0.43.0

- FIX (a displayed figure changes), web page: FROZEN counted every baseline row, so guard rows held at or under a kind's limit (a `family` kind
  with limit 20 holding 98 rows all valued 0, `ce` rows at or under `new-package-ce`, `concepts-total` rows valued 0 at limit 0) inflated it. It now
  counts only rows past the kind's limit (a kind with no limit row is a frozen kind: every row counts, a 0-valued one too, as `past_limit` has it).
  The row list still shows the rows at or under the limit, under "held at or under the limit, not counted", and a kind whose rows are all held
  links to that list. The measured-rows table's `frozen` column counts the same way. The results artifact is unchanged: `frozen` stays every
  baseline row, the page applies the limit. BREAKING: none.

### v0.42.1

- FIX, ratchets-bump: a run's sbt temp directory (`java.io.tmpdir`, `TMPDIR`) was `~/.cache/ratchets-bump/<tag>-<epoch>/<repo>/tmp`, which put
  sbt 2.1.3's forked-test socket (`<tmpdir>/.sbt-fork-ipc/fork-<random long>.sock`, `WorkerExchange.newIpcSocketPath`) at 105 bytes against
  macOS's 104-byte limit, so every forked `testOnly` in the bump's server failed with `Unix domain path too long`. It is now
  `/tmp/rb/<epoch>-<consumer index>`, and a consumer whose scratch would put that socket over 104 bytes is refused (`stopped`, naming the path).

### v0.42.0

- BEHAVIOUR CHANGE, concept_gate: a concept group whose members ALL sit in files the baseline holds no row for (the `--range` start's
  baseline for a `check`; the baseline before the write for an `update`), in a language it held a total for, is refused even when
  `concepts-total` holds. One commit fixing a duplicate and adding another in new files nets zero and no longer passes. A split or an
  extraction that leaves a member in a baselined file still passes. Cost: a pair moved wholly into new files in one commit is refused
  (move one member per commit). Must-match and must-not-match tests in `test_concept_gate.py`.
- BREAKING: `Coupling.scala` (822 lines) and `Families.scala` (717) are split by responsibility, so public nested types move to
  top-level objects of the same package (`ratchets.bytecode`, `ratchets.quality`); output is byte-identical on the maximal consumers.
  `Coupling.Collaborators` (and every member: `classify`, `ownReason`, `coupledEdges`, `data`, `unitOf`, `infrastructureType`,
  `FunctionTypes`, `ValueTypes`) is now `ratchets.bytecode.Collaborators`; `Coupling.Exemption` and `Coupling.Exemptions` (class and
  companion: `parse`, `empty`, `matches`, every `*Kind`/`*Kinds` constant, `contracts`, `contractsOf`, `dataLimit`, `distanceLimit`,
  `ceFoundations`, ...) are now `ratchets.bytecode.Exemption` and `ratchets.bytecode.Exemptions`; `Coupling.Layers` (class and
  companion `parse`) is now `ratchets.bytecode.Layers`. `Families.Place`, `Source`, `Shape`, `Helper`, `OverLimit`, `Openness`,
  `Origin`, `TypeDef`, `Resolver`, `read`, `typesOf`, `logicPlaces`, `PointMarker`, `pointBlocks` and `isPointMarker` are now
  `ratchets.quality.FamilyTypes.*`; `Families.sources`, `readAll`, `measure`, `measureWith`, `productionRead` and `testRead` are now
  `ratchets.quality.FamilyMeasure.*`. A consumer fixes its imports and qualified names. Members that moved with their types:
  `Exemptions` (`fanOutLimit`, `isRoot`, `moduleFoundations`, `AllKinds`, `SingleKinds`, `DataKinds`, `DistanceKinds`, `FanOutKinds`,
  `ContractKinds`, `ContractSizeKind`, `CeKind`, `CeFoundationKind`, `ModuleFoundationKind`, `ModulePairKind`), `Layers` (`layerOf`,
  `rankOf`, `ordered`, `units`), `Shape` (`Trait`, `AbstractClass`, `ConcreteClass`, `ObjectDef`, `Anonymous`, `isAbstract`), `Openness`
  (`Open`, `Closed`), `Origin` (`Production`, `Test`), `Place.isBefore`, `TypeDef` (`where`, `production`, `pointLines`, `logicLines`,
  `scenario`) and `Resolver.resolve`. Signatures that name `Exemptions` as a parameter type changed with it:
  `CouplingSimulation.simulate`/`Simulated`/`Inputs`/`report`/`exempted` and `ExemptionSlack.subjects`/`target`.
### v0.41.3

- BEHAVIOUR CHANGE, counts may rise (a consumer lane kept helpers at cyclomatic 2 this way, 2026-12-24). Python
  `mixed` and cyclomatic: a function that does IO, handed to `map`, `filter`, `any`, `all`, `next` or
  `itertools.starmap` (directly or through `functools.partial`), now counts as the loop and decision it replaces, as
  the v0.36.0 anti-gaming rule says; `next(filter(None, map(read_x, xs)), None)` scores like its `for`/`if`/`return`.
  A function handed in by name also counts as called for reach. A pure predicate over plain data
  (`sorted(filter(str.isdigit, names))`) is unchanged. Measured on the maximal consumers: a few new `mixed` rows,
  each a real hit; rewrite them as plain loops rather than exempting them.
- JVM export: each `target/ratchets/<module>.tsv` is replaced by one atomic move, so a reader sees the old file or the
  new one, never none (sbt's `IO.move` deleted the target first; a 20,000-replacement probe read the file missing
  1,318,972 times before, 0 after).
- No behaviour change: 8 more of the library's own JVM self-measure rows are struck by splitting long methods into
  private named steps; output is byte-identical on the maximal consumers.

### v0.41.2

- BEHAVIOUR CHANGE, counts only fall (two false matches consumers reported, 2026-12-24; each beside a must-match
  test). Python concepts: a script's entry guard `if __name__ == "__main__":` over bare calls
  (`sys.exit(main())`) is header, like imports, so it no longer lengthens a shared fragment past the threshold; a guard
  holding a loop or other logic still counts. Python `effect`: `time.gmtime(secs)` and `time.strftime(fmt, t)` format
  a value the caller passed and are pure; `time.gmtime()`, `time.gmtime(None)`, `time.strftime(fmt)` (they read the
  clock) and `time.localtime` (it reads the time zone) stay effects. A filesystem existence test (`os.path.isdir`,
  `os.path.exists`) stays a `files` effect: it reads disk state.
- No behaviour change: the library's own duplicate concepts fall to zero in every language (py 12, js 8, scala 20 ->
  0) and 58 of its own JVM self-measure exception rows are struck by splitting ClassReferences, Coupling,
  MixedEffects and Families by responsibility; new helpers are package-private, so the public API is unchanged.
- web tests: the scratch submodule commit turns signing off, so a global `commit.gpgsign=true` no longer makes the
  test wait on a signing agent.

### v0.41.1

- BEHAVIOUR CHANGE, counts only fall (two false matches a consumer reported, 2026-12-24; each beside a must-match test). JVM
  `mixed`: a partial-function lambda of exactly two arms, neither a last unguarded `case _` (`.flatMap { case true => a();
  case false => b() }`), counts one decision, as the same two arms written as a `match` already did; a guard still counts,
  and three arms or more count as before. Cyclomatic and cognitive are unchanged. JVM `mixed` thin dispatch: a library
  name (`Success`, `Failure`, `Some`, `None`, `Left`, `Right` ...) qualified by an object that is not the standard
  library's (an actor's `Status.Success(x)` / `Status.Failure(e)`) is the user's own type, so a `match` on a parameter
  taking it apart can be a thin dispatch; bare and `scala.util.` / `util.` names stay the library's. The measure reads
  source text with no symbols: a name imported from the user's object and written bare still reads as the library's.
  Re-run `update` for the `mixed` rows that fell.

### v0.41.0

- BEHAVIOUR CHANGE, counts only fall (false matches consumers reported, 2026-12-24; each beside a must-match test of the nearest
  real duplicate). concept_gate, Python: every form of a `sys.path` edit (a slice assignment, `+=`, an `if` holding edits alone)
  is script header; path arithmetic over `__file__` alone (`HERE = os.path.dirname(os.path.abspath(__file__))`, `REPO =
  Path(__file__).resolve().parents[1]`) is header at the top level and one token inside a function; two or more consecutive
  calls of one receiver's one method (an option table) keep their literals' texts in any function, so two mains adding other
  options no longer match on their scaffold; a def whose body is one delegation, or a method that only stores values holding
  no logic into its receiver's fields, is no unit (and so no fragment). JVM cyclomatic: a partial function of one unguarded
  irrefutable case (`{ case (a, b) => ... }`) adds no path; `mixed` is unchanged. Re-run `update` for the rows that fell.
- Not changed, the rules doing what they state: a flat `match`'s arms (one path per case, Sonar's switch), `[ -n "$x" ] ||
  continue` (one decision, as the `if` it stands for), a Scala fragment of the same calls with the same literals, a
  comprehension with an `if` over an effect's value (`mixed`, the owner's 2026-12-22 rule), and a module-level
  `Path(__file__).resolve()` (no import-io: pathlib is no effect).

### v0.40.1

- api_guard: a lost Python line whose function name another module also carries (`spec_for` is in nine) must be named in the
  BREAKING section with its dotted path (`concept_gate.spec_for`); a bare `spec_for` named all of them, so v0.40.0's change to
  `concept_gate.spec_for` (it gained `covered`) was announced only by that ambiguous word. A Python function that only gained
  parameters with a default is no longer a break.
- The JS readers (`concept_units.js`, `family_typescript.js`) parse with the pinned `typescript` (`pinned_typescript.js`, from
  `JS_QUALITY_NODE_MODULES`), not the first `typescript` node finds: a library checkout below a consumer's `node_modules` read
  the consumer's copy, and typescript 7.0.2 there failed "not measured".

### v0.40.0

- concept_gate reads Scala: `concept-languages` takes `scala`, read from the units file (`concept-scala-units`, default
  `target/self/concept-units.json`) the new JVM main `ratchets.quality.ConceptUnits` writes over the production Scala with
  scalameta (the same unit rows as the JS reader, each source's SHA-256 beside them). The gate works out the production Scala
  itself and refuses, exit 2 naming each file, a units file missing, a source unread, one the file lacks or holds beyond that set,
  or one changed since; a named language that reads no source is exit 2, never a fall; per-language floors `concept-files-<language>`. A consumer's quality task runs the main beside the other JVM measures.
- BREAKING: the verdict is one `concepts-total <language>` row a language (was one `concepts-total all`), so a language joining is
  frozen at what it measures instead of raising a total no trailer could admit. Migration: the bump commit's `concept_gate update`
  writes the languages' rows in place of `all`, admitted only while the languages it covered (the registry's `concept-languages`
  at the newest commit holding it) together do not pass it, a language it did not cover joining frozen; then commit the baseline. A consumer adding `scala` (or `js`) later does the same: `check` refuses the new row until `update` records it.
- BREAKING: `concept_js.unit_of` moved to `concept_units.unit_of(row, reader)`; `concept_gate.total_rows`, `rows_text` and
  `groups_text` take the named languages; `grouped` and `measured_groups` count the files a language; `spec_for` and `judged`
  take the languages a v0.39.0 total covered.

### v0.39.0

- concept_gate: a concept duplication measure and its ratchet, opt-in per consumer (`setting concept-baseline`; one commit adds
  the setting, its floor row and the baseline `update` writes). Python (`ast`) and JS/TS/Svelte (the pinned `typescript`); Scala
  is not read yet. Same-shape, near (85 %) and fragment (35 shape tokens) matches over normalised syntax trees; the
  verdict is the repo-wide `concepts-total` (limit 0, only holds or falls, no trailer admits a rise), with per-file
  `concepts <file>` rows re-recorded by every allowed `update` (a member moved or a file split is no rise; one commit
  removing a duplicate and adding another nets zero and passes); a refused `check` names the files that rose; a source that does not parse is exit 2 naming it; `groups` names both places of every pair and why.
  The library holds itself to it (`quality/concept-baseline.tsv`; `bin/ratchets` runs it).

### v0.38.1

- parity: an exit 2 (could not judge) on either side of a compared run is never explained by a declared row; a judge that crashed and quoted a declared key compared as explained.
- api_guard: a lost public member counts as named in the BREAKING section only as a whole identifier (`face` was named by the word `surface`, so a short member name passed any announcement).

### v0.38.0

- BREAKING: two unused public Python names removed: `py_functions.is_elif_child` (one caller, `cognitive`, which now holds its
  one-line test) and `trailers.message_of` (a pass-through to `GitRepo.message`; its callers use that directly).
  No behaviour change.

### v0.37.4

- `design_check` records the keys its exemptions table keeps in the measured rows (`RATCHETS_RESULTS_DIR`), under
  `exceptions=<the table>`, like every gate whose engine reads its table (found 2026-12-22 by an end-to-end release test).
  Before, it recorded only the rows its engine judges, so a release that strikes an exemption (the key falls within its rule)
  could pass no parity run: undeclared, `parity verdicts` and `updates` refused the line `DESIGN EXEMPTION REFUSED: <kind> <key>:
  within its rule now (or gone): strike its exemption`; declared, `parity rows` called the declared `-` row stale, since no
  recorded row changed. Consumer-visible: a consumer comparing design rows recorded by an older release sees a `+` row per kept
  design key once (results artifact: the design gate's `exceptions` and `past_limit` now list the kept keys, as `results.py` says
  they should). Additive (no BREAKING): `design_check.record_measured`.
- `bin/test` runs a measure-changing release end to end before any tag (`python/tests/test_release_end_to_end.py`, about 20 s;
  Checks above), the structural answer to v0.37.0 to v0.37.3, where each consumer-side gap showed only once the previous one was
  fixed. Each of those four fixes, put back one at a time as a mutant, turns it red (the commit adding it names the assertion).
- `bin/ratchets-bump` RUNS EVERY PARITY STEP and reports them together (the owner, 2026-12-22: a measure-changing release took five
  consumer-CI rounds of about 80 min, each gap showing only after the previous one was fixed). Before, the first failing `parity` row
  stopped the consumer; now every `parity` row runs (rows, verdicts and updates are one row each), and the stop is one summary:
  `parity: N of M steps failed: <step> (differs, rc 1 | could not tell), ...`, then each failed step's every `UNEXPLAINED` line (or the
  tail of its output when it printed none). Exit 1 when any step found a difference, else 2 when one could not run; `before` and the pin
  still stop at their first failure (nothing to compare without them). New consumer-table row `expected FILE` and placeholders
  `{expected}` (that path, in every row that uses it, so the one table reaches all three stages; a row using it with no `expected` row is
  refused) and `{sample}` (10: the verdicts stage's `--count`, a bump judging the newest 10 ranges and the fixtures, the CI keeping its
  200). Measured 2026-12-22 on a 220-commit fixture with a no-op judge: harness 6 s at `--count 10`, 16 s at 200; a real judge adds
  its own time twice per range. Additive: `bump_plan.StepOutcome`, `bump_plan.parity_summary`, `bump_plan.step_lines`, `bump_table.expected_path`, `bump_plan.PARITY_SAMPLE`,
  `bump_plan.fill_row`, `bump_table.Consumer.expected`, `bump_run.Failure.output`. The bump lock is unchanged.

### v0.37.3

- AN INTRODUCTION'S LIMIT COUNTS ONLY THE ROWS ITS BASELINE WRITES (regression in v0.37.2, reported 2026-12-22 by a consumer, shown
  by a test): `design_check.measured_at` counted every finding under the scope at the introducing commit, the keys the design
  exemptions table keeps too, so a valid introduction whose frozen rows were within its limit was refused once its kept keys
  pushed the count past it. The measure at the introducing commit now drops the keys that commit's exemptions table keeps
  (`design_check.kept_rows`, the rule `update` writes the baseline by); a key kept in a later commit of the push is judged by the
  exemptions table as before. A design mutant pins the exclusion. No API change.

### v0.37.2

- `parity_run updates --expected FILE` (reported 2026-12-22 by a consumer: the Baselines step demanded byte-identical baselines
  and one exit code, so a release that adds findings, whose library-side update refuses or records the rise, could never pass it,
  every row difference declared or not). A baseline may now differ only in rows whose `kind key` the table declares (the
  remainder byte-identical: header, comments, order and line endings included), and the exit code only as a success beside a
  refusal of declared rows (its differing output declared keys plus that gate's update frame, the refusing side naming one).
  Anything else is printed `UNEXPLAINED`. Without the flag nothing changes. The update's frame lines moved into `frame_text`
  (`WROTE`, `REFUSED_RISE`, `RISES_RECORDED`; the engine prints through them, same text) and every gate's frame recognises
  them (`test_gate_frames`). Additive (no BREAKING): `parity.unexplained_baselines` / `undeclared_baseline_lines` /
  `declared_row` / `unexplained_update` / `unexplained_update_by`, `parity_run.Judges.updated` (`Judges.update` kept).
- THE INTRODUCTION freezes the state it introduces, not whatever its push brings after it (reported 2026-12-22 by a consumer,
  shown by a test: a push of the commit adding a `scope` row plus a later commit adding an unrelated finding under the same
  prefix went green while the scope's limit had room, and the same finding was refused once the introduction was on main). A
  new row under an introduced scope is admitted only when the design measure finds it at the commit adding the scope row
  (measured in a detached worktree of that commit), at most at its value there, while that commit's new rows under the scope
  number at most the limit; with no pushed commit adding it (`update`, a check of uncommitted work) the measure judged is the
  introduction's, as before (`design_scopes.fresh_under` keeps that meaning for its limits). Additive (no BREAKING): new
  `design_scopes.Introduction`, `Measure`, `introductions`, `introducing_commit`, `frozen_under`, `fresh_introduced`,
  `design_check.measured_at`.

### v0.37.1

- `parity_run verdicts --expected` accepts the keyless frame of a gate a range flips between held and refused (reported
  2026-12-22 by a consumer: the summary `design rules: within ...` turning into `DESIGN RULES GREW past ...:` and its advice named
  no key, so no such range could ever pass, every keyed line declared or not). A frame line is explained only when it is a library
  gate's summary, row header or advice (`frame_text.py`, the templates the engine prints; `gate_frames.py`, each gate's from its
  own `spec_for`; advice only where it closes the gate's block), the same difference holds at least one row of THAT gate (an item
  under its header), and every such row names a declared key. A row's gate is where it is printed, not its kind: gates share kinds
  (`cognitive` is Python's, JS's and Swift's). Still red: frame lines with no row of their gate, any undeclared row of it
  (`  - ... and N more` included), another gate's frame, text no gate prints. Additive (no BREAKING): `frame_text`, `gate_frames`,
  `parity.framed_lines` / `differing_by_role` / `frame_roles` / `line_role` / `names_any` / `unexplained_by` / `side_changes` /
  `unmatched`, `baseline_ratchet.ADMITS_*`,
  `file_quality.KEPT_MOBILE`; the engine prints the same bytes.

### v0.37.0

- `bin/ratchets` removes its measure log on every exit path (an `EXIT` trap); before, each run left a `tmp.*` file behind, on a
  clean run, a violation and a failed measure alike.
- `bin/ratchets-bump`: taking over a dead holder's lock is one claim (`<lock>.takeover`) that re-reads the holder inside it. Before, two
  bumps that both read the same dead holder could both proceed: the second removed the first one's fresh lock and took it too.
- `ratchets.parity_run verdicts` takes `--expected FILE`, the expected-diff table `rows` takes, so a measure-changing release
  declares its row differences once and both steps accept them (before, `verdicts` had no equivalent and went red on every such
  release). A verdict difference is accepted only when every differing line names a declared key (`kind key` as whole words); an
  undeclared key, a line naming no key and an exit change no line explains stay red and are printed as `UNEXPLAINED`.
- Measure change (no BREAKING; rows move): a Swift statement header's own block is no closure call. v0.36.0 read
  `while let change = pending.first {` (likewise `if let`, `switch`, `for ... in xs.filter {` and every other higher-order name) as
  `.first { closure }` and added its loop and condition when the function reaches an effect (a function went 6 to 8 with no code
  change). A bare `.name {` ending a line that starts `if` / `while` / `guard` / `switch` / `for` (or continues such a condition after
  a `,`) is the statement's block: Swift allows no trailing closure there. Still closure calls: `xs.first { $0.ok }` and
  `xs.first(where: { ... })`, also inside a header. Kotlin conditions are parenthesised, so none read wrongly (pinned). Consumer-visible:
  Swift `mixed` rows FALL (by 2 per such header in a function reaching an effect); nothing rises.

- Measure change (no BREAKING; rows move): the same loop counts the same in every spelling (a consistency fix within v0.36.0's item 2,
  the owner's "c" choice). v0.36.0 freed `for x in xs: f(x)` and `list(map(f, xs))` over a value reaching no effect, but still counted
  `[f(x) for x in xs]` as a decision. A list, set, dict or generator comprehension of ONE generator, no `if`, whose element is ONE call
  on the loop variable (a dict: the key or the value) over a value reaching no effect is now no decision either. Still decisions: a
  comprehension with an `if`, one with nested generators, a `filter`, a comprehension handed straight to `any` / `all` / `next` (an
  early stop), and any of them over a value reaching an effect. JS has no comprehension: unchanged. Consumer-visible: Python `mixed`
  rows FALL (by 1 per such comprehension in a mixed function; a row below the cut is struck); nothing rises.

- Measure change (no BREAKING; rows move): the `state` rule's module-level `functools.lru_cache` / `cache` now also counts a cached
  function that reaches an effect through a call into ANOTHER measured Python file (`from x import f` / `import x`, then `f()` /
  `x.f()`, `f` reaching a file read, a process or any injected effect): v0.36.0 followed only same-file helpers and adapter modules, so
  a cached `read(path)` over a helper module's `open` was free. A call into the standard library or an unmeasured file follows
  nothing; a cache over a pure imported function stays free. Consumer-visible: a consumer with such caches sees `state <file>`
  rows rise (a new row, or +1 per cached function) that v0.36.0 did not count. `mixed` follows the same calls: the next entry.

- Measure change (no BREAKING; rows move; rises): Python's `mixed` rule follows a call into ANOTHER measured Python file, as JS's
  already did (the owner, 2026-12-22, applying the 2026-12-19 rule "moved to another file, the IO is still reached"). v0.36.0
  followed only same-file helpers and adapter modules, so a decision over `helpers.run(...)` whose `subprocess.run` sat in a
  measured `helpers.py` was no `mixed` row. Followed, transitively and through measured modules only (a cycle reached once), in
  five forms: `from a.b import f; f()`, `import a.b; a.b.f()`, `from a import b; b.f()`, and the relative `from .b import f; f()`
  and `from . import b; b.f()` (one directory up per extra dot; `python_facts.alias_of` binds a relative import's names now, where
  it dropped them). A value choice (`x if c else y`, `and` / `or`) over such a call is a decision too. Unchanged: a call into the
  standard library, a third-party package or an unmeasured file follows nothing; a pure imported function is free; a dispatch
  head on an imported call is still judged by its module (as in JS); the module graph (fan-out, cycles, packages) still holds no
  relative edge. The `state` cache reading shares this reach, so it follows relative imports too. Consumer-visible, measured
  2026-12-22 on each consumer's origin/main against the library's main before this change: one consumer
  +1,020 new `mixed` rows and 108 raised (values +4,688 in all), a second +71 new and 1 raised (+326), a third +1 new (+12), two
  more none (14 and 30 Python files, no row either side). Nothing falls. A consumer's bump records the rises as its gate allows (a baseline update, or dated exemption rows).
- Additive (no BREAKING): `design_lint.relative_functions` (the files a relative import's call may name) and
  `through_python_imports` (a Python choice's imported calls read as `reach:`); `rows` now judges `mixed` by
  `reaching_through_imports` (`reaching` stays a module's own reach). The library's own tests gained 7 `mixed` rows from the
  change, kept as dated rows of its design exemptions table.
- BREAKING: snapshot lines only, no compiled type changes: 46 public Scala vals whose type the source left to inference now state it
  (`Int`, `String` or `Double`, the type the compiler inferred), so their snapshot lines change from `: _` to the written type:
  AlwaysOn, BypassWeight, CeFoundationKind, CeKind, CloneTokens, CollaboratorDistanceLimit, ContractSizeKind, Contributors,
  DataBagLimit, DataFanOutLimit, DataMeasure, DecisionCut, DefaultDistanceLimit, DefaultDistanceMinTypes, DefaultFanOutLimit,
  DefaultNewPackageCeLimit, DensityFloor, DestructuringCase, FanOutMeasure, FileName, Format, HelperTokens, LogicFanOutLimit,
  MethodCut, MinimumCoUsingMethods, MinimumTokens, ModuleFoundationKind, ModulePairKind, OptionalFor, PackageMeasure, ParameterLimit,
  PerMembers, PointMarker, RegistryShare, RequestPrefix, RulesTable, SameMembers, SequencingFor, Serving, Shown, Similar,
  SourcesHeader, SqlPredicatePrefix, TwoArmCase, TypeTestCase. `ApiSurface.inferred` is new, and `ApiSurfaceTest` refuses a public val
  or def without an explicit type, naming file:line, so the API guard now compares every public member's type (the owner, 2026-12-22:
  "yes").

### v0.36.0

- Measure change (no BREAKING; rows move): the `mixed` rule reads a function's CHOICES (`model.Choice`, a new `Function.choices`;
  the owner, 2026-12-22: "stop rewarding gaming, stop punishing plain code").
  1. A value choice none of whose operands reaches an effect is no decision: `a if c else b`, `c ? a : b`, `and` / `or` (JS `&&`,
     `||`, `??`; Swift `&&`, `||`, `??`, a ternary; Kotlin `&&`, `||`, `?:`), anywhere, an `if`'s condition too. One with an operand
     reaching an effect (`x is None or not probe(x)`, `probe` a same-file IO helper) still counts. Swift and Kotlin read it a line
     at a time (the text extractor has no expression extent): a line's operators are free when the line holds no effect candidate.
     Rows FALL.
  2. Python and JS only: a `for` (JS `for ... of` / `for ... in`) whose body is ONE call on the loop variable (an argument or its
     receiver: `for p in procs: p.kill()`), no guard, no other statement, no `else`, over a value reaching no effect, is no
     decision. Scala is unchanged: its `for ... do` still counts (the owner's 2026-12-17 "2B" rule; `MixedDecisions` untouched);
     Swift and Kotlin loops still count. Rows FALL.
  3. Anti-gaming: `map` / `filter` / `next(filter(...))` / `list(map(...))` / `any` / `all`, and JS `.map` / `.filter` / `.find` /
     `.some` / `.every` / `.forEach` (Swift and Kotlin collection methods handed a closure alike), whose function reaches an effect
     count as the loop and condition they replace: `filter` / `.find` / `.some` / `.every` 2, `map` / `.forEach` 1, `any` / `all` 1
     (the condition over their argument's own loop). `map` / `.forEach` with a function of ONE call on the element (`map(f, xs)`,
     `xs.forEach((x) => send(x))`) is item 2's loop, judged by the value it runs over. Rows RISE.
  4. A module-level `functools.lru_cache` / `cache` on a function reaching an effect (the gate's own reach: injected effects,
     adapters, same-file and imported helpers) is module `state`, one more on the module's `state` row (`Module.cached`); a cache
     on a pure function stays free. Rows RISE.
  JS: the library's `node/js-quality/facts.js` writes each function's `choices` (new `facts_choices.js`); a consumer's own extractor
  that writes none keeps its old counts. Each reading has a must-not-count case and its must-count twin
  (`python/tests/test_design_choices.py`: Python, Swift, Kotlin; `test_js_facts.py`: JS), proved red by `test_design_mutation.py`
  (15 new mutants) and `test_js_facts.py`'s 5 choice mutants.
- The library's own Python under the new measure: 8 `mixed` exemption limits fall and 2 rows are struck (pure `and` / `or`);
  `tool_git.shared_runner` (a functools cache on the process's one subprocess runner) is a new `state` row, kept as a dated
  exemption.
- Fix: `python3 -m ratchets.py_types update` wrote the two `limit` rows in the order the registry's trailer setting gave
  (`pyright-other` first with a `pyright-trailer`), so a baseline written the header's way swapped on every run. It now writes
  them in the header's order (debt kind, then `pyright-other`) with or without a trailer, byte-identical run to run
  (`Spec.order`, new and defaulted).

### v0.35.2

- Fix (no BREAKING): v0.35.1's `CouplingLimitsSpec` read `src/main/scala/.../CouplingBaseline.scala` relative to the working directory, so
  it passed in the library (run from `jvm/`) and failed with `NoSuchFileException` in a consumer's quality module (core's unit job). It
  now finds the file with `LibraryTree`, like every other spec. Guard: the library's own JVM specs run from `jvm/target/consumer-cwd`
  (`Test / baseDirectory`), a directory holding no source, so a spec that reads a working-directory-relative path goes red here first.

### v0.35.1

- Fix (no BREAKING): `limits.tsv`'s `kind` rows held words of the baseline header's prose (`an`, `ordered`, `to`, `for`, `quality`,
  `tsv`, ...: v0.35.0 parsed each header entry's text, and the `layer-violation`/`rank-violation` entries have no two-space gap). They
  are now exactly the row kinds a coupling baseline holds: limit, module-edge, cycle-edge, ce, fanout, distance, distance-cap,
  layer-violation, rank-violation, logic-fanout, datafanout, databag, collaborator-distance (`CouplingLimits.kinds`, declared). The
  spec holds the set to the kinds `CouplingBaseline` and `DataCoupling` write and to the header documenting each. A consumer that read
  the `kind` rows sees 13 rows where it saw 33.
- Fix: `python3 -m ratchets.overlap` read no row and passed when every table was missing (it said "3 baseline/table pairs read",
  exit 0). It now says what it read (`1 of 2 named baseline/table pairs read (2 rows)`: pairs whose two files are present, and their
  rows); no row read from any pair is exit 2, as is a `--pair` naming a file that is not there.
- Fix: the results artifact read a coupling exemptions table (`kind pattern limit|exempt owner why [added]`) as the exception model
  (`kind key added why limit`), so a `ce` row came out added "28", why "core", limit null. A row whose third cell is a number or
  `exempt` is now read by its own columns (`exempt` is no limit; no sixth cell is added "").

### v0.35.0

- Additive (no BREAKING): `CouplingReport` writes `limits.tsv` beside its fan-outs output (beside its rows output when it is given no
  fan-outs path), on every run, before any gate judges, so a refused run leaves it too. Consumers read their effective limits from it
  and no longer regex `Coupling.scala`, `DataCoupling.scala` or `CouplingBaseline.scala`. Rows are `section<TAB>name<TAB>value<TAB>source`:
  `limit` (fanout, new-package-ce, distance, distance-min-types, logic-fanout, datafanout, databag, collaborator-distance, method-cut,
  decision-cut; source `default` or `setting`, the consumer's), `measure` (fanout-measure, distance-measure, data-measure) and `kind`
  (each row kind the baseline header documents, source `header`). A drift test finds every limit, cut and measure constant of
  `Coupling` and `DataCoupling` by reflection and fails when one is missing from the file. New `ratchets.bytecode.CouplingLimits`.

### v0.34.0

- BREAKING: a row is frozen OR exempted, never both (Paweł, 2026-12-21: "disallow frozen that's also excluded ... can be one or the other"). A
  `kind key` held by a baseline and by the exception table beside it is now refused by every gate that reads the pair: the engine's gates
  (`py_quality`, `js_quality`, `file_quality`, `shell_gate`, `jvm_gate` quality), `design_check` (`design-baseline` and `design-exemptions`) and
  `jvm_gate` coupling (new setting `jvm-coupling-exceptions`, default none: the coupling exemptions table; the coupling baseline `update`
  now leaves out a key it holds). Exit 1, one line per key: `<baseline> and <table> both hold <kind> <key>: a row is frozen (debt that only
  falls) or exempted (accepted with a reason), not both -- delete one`. `update` writes an exempted key to no baseline, so `update` is the
  cure for a quality, design or shell baseline; a coupling baseline a consumer's own script writes (one `ce` row for each package, the
  exempted ones too) needs that script to leave the exempted keys out. Find the overlaps in a checkout before upgrading:
  `PYTHONPATH=<ratchets>/python python3 -m ratchets.overlap list [--pair BASELINE=TABLE]...` (the registry's pairs, and each `--pair` for a
  baseline and table no library gate reads, e.g. `quality/baselines/coupling-baseline.tsv=quality/baselines/coupling-exemptions.tsv`);
  `check` is the same list with exit 1. No new row, verdict or baseline otherwise.

### v0.33.1

- Fix: v0.33.0 called rows stale whose deletion the coupling ratchet then refuses. Its `root` verdict compared the measure with and
  without the row but left out every `ce` row within the new-package limit, so a root keeping its package's Ce at 0 (deleting it: 0 -> 3,
  a rise the ratchet refuses) was "stale"; and every row was judged alone, so two rows that each cover the other (both stale alone)
  were both refused, though deleting both raised a row. Now every stale verdict of a kind the measure reads (`root`, `class`,
  `registry`, `config`, `package`, `foundation`, the data kinds, `ce-foundation`, `module-foundation`) is confirmed by the
  counterfactual: the stale rows are taken away together in table order and the measure (every baseline and data row, no row left
  out) re-run; a row whose removal with the stale rows before it adds or raises a row is `live`. The counterfactual only ever turns a
  stale verdict live, never the reverse. `ce` and `module-pair` rows (the measure never reads them) keep their limit check. A `root`
  row's `limit` column is now empty (a root is no fan-out exemption), and a stale row with no `measured <= limit` reads
  `stale exemption: <kind> <subject> exempts nothing (<why>); delete the row` (was `... is not judged (...)`). A gone row is left out
  of the measure's table (a gone `ce-foundation` / `module-foundation` row was already an error to it).

### v0.33.0

- BREAKING: a stale coupling exemption is refused. `CouplingReport` now measures every row of the exemption table
  (`ExemptionStatus`, one answer for every kind of `Exemptions.AllKinds`) and, after it has written every output, prints
  `stale exemption: <kind> <subject> measured X <= limit Y; delete the row` (or `... names nothing in the code (gone: ...)`,
  or `... is not judged (...)`) for each row that exempts nothing and exits 1; a row that cannot be measured (the graph has no
  class) is exit 2. A consumer with stale rows (a `class` row whose class is back within the fan-out limit, a `package` /
  `foundation` row whose package is within the distance limit or under `distance-min-types`, a `root` row whose removal
  changes no row, a `ce`, `ce-foundation`, `module-foundation`, `module-pair` or data-kind row likewise) fails its coupling task
  until it deletes them. Find them first: `CouplingReport ... --exempted OUT` writes `kind subject measured limit verdict` for
  every row and fails the same way, so run it, read `OUT`, delete the `stale` / `gone` rows. `contract`, `member` and
  `contract-size` rows declare a contract, not a limit exemption: `notjudged`, never refused. `Exemptions.KnownKinds` (private)
  is now the public `Exemptions.AllKinds`; `DataCoupling.classLimit` is new. The library's maximal consumer fixture keeps its
  slack-report subject as a frozen `fanout` row of its baseline, since no class of the library is past the limit.

### v0.32.0

- BREAKING: shipped unannounced in v0.30.0, announced here: `Coupling.BaselineHeader` moved to `CouplingBaseline.BaselineHeader`;
  `ExemptionSlack.controllerSeams` and `ExemptionSlack.required` moved to `ControllerSeams` (`required` lost its Boolean `controller`
  parameter). A consumer's Scala specs call them, and its build failed to compile. Cause: `api_guard` guarded the JVM's `main --flags`
  lines only. Now it guards every public member: `ratchets.ApiSurface` (scalameta over `jvm/src/main/scala`, written to
  `target/self/api-surface.txt` by `sbt apiSurface`, which `sbt measureSelf` and `bin/test` run) lists each public object, class, trait,
  enum, type, given, enum case and member as `jvm <package>.<Owner>.<member>(<parameter types>): <result type>` (`_` where the source
  leaves the result to inference, a default value shown as `= _`); `api_guard` reads that file and refuses it (exit 2) when its
  `# sources <sha256>` first line is not the fingerprint of the sources now on disk, or when it holds fewer than 600 lines (it holds 892).
  A member marked `private` or `private[x]` is not public: that is how to mark an internal one, and everything inside a private
  type is internal. (Since v0.37.0 no public member leaves its type to inference: `ApiSurfaceTest` refuses one.) The announcement rule is stricter too: the
  newest section must mention the name (the last dotted part: `BaselineHeader`, `judge`) of every lost line, so an unrelated `BREAKING:`
  line no longer announces a different break (v0.30.0's only one named the Families main). Python signatures only: `api_guard.announced`
  takes the lost lines (defaulted). The snapshot grows by the Scala surface; nothing else changes.
### v0.31.0

- BREAKING: none (additive). A registered ratchet table says what it holds: the registry's new `table-language <path> <Language>[,...]` row
  (`measurement` for rows that measure no code); `python3 -m ratchets.tables languages` exits 1 naming each registered table (a `table`
  row, a `floor` row's baseline, a `quality-language` baseline) with none, and this library's own registry is held to it. The results
  artifact is version 2: each gate carries `languages` (its baseline's declaration); version 1 documents are still read by the loader and
  the page. The web page (cache version 0.3.0) gives every row its language from facts: the key's extension, then what the key names at
  that commit (a script's `#!` line, the files under a directory), then its table's declaration, so no registered table's row is
  `unknown` (extension-less scripts, directories, JVM names with no package shape, module edges, pyright module names, a boot's phases).
  `config.Config` gains `table_languages`; `results.results` and `results.gate_result` take the registry's languages (defaulted).
### v0.30.0

- BREAKING: the Families measure's command-line main is now `ratchets.quality.FamiliesRun` (was `ratchets.quality.Families`; same flags): a consumer's `jvm/consumers/mains.tsv`-style row naming the old class changes it. Otherwise additive. A registry `table` row takes `distinct=yes` (default no): the table refuses a `why` another key already gives
  (`exemptions.repeated_reasons`; one key's rows of two kinds may share), so a reason copied from a template once per kind cannot stand.
  The library's `quality/jvm-exceptions.tsv` sets it and now holds a reason written for each of its 136 rows (185 before; 49 were struck, the
  code fixed instead: boolean-parameter, string-id, swallowed-error, effect, parameters, mixed, a repeat-reads site, two oversized files, the
  clones of ListEmpties/OptionalBooleans, the rule-table preface, layer/rank violations and the effect `how` walk).
### v0.29.0

- BREAKING: `bump_paths.split_changes` also returns the version file's zero-context diff, and `bump_paths.judge` takes it
  (`version_diff`, default none): `python/ratchets/version.py` is class `run` (`ratchets.results`, which consumers' CI runs, imports it),
  yet a release whose diff changes exactly its `VERSION = "..."` line and nothing else counts it as inert, so a release whose only
  code change is the version number takes the bump's fast path ("version label only" in the decision). Any other line of
  version.py, or any other `run` path (results.py included), keeps the full parity. `consumers/bump-classes.tsv` classes
  results.py and version.py `run`, and `test_bump_paths` requires every module this README tells consumers to run with `python3 -m`, and what it imports, to be `run`.
### v0.28.0

- Fix: a bump step's bound is what is left of the consumer's `timeout` row (it was capped at 1 h, so a consumer's CI parity of 80-90 min was killed with rc 124 on the v0.26.1 and v0.26.4 bumps although its CI run finished green); a step ended by its bound is reported as `STEP timed out after N s (bound: the consumer's timeout, ...)`.
- BREAKING: `bump_cli.bump_all` gained the keyword `classes`, `bump_ports.Host` the method `library_changes` (its one implementer,
  `bump_host.RunnerHost`, has it), and `bump_run.Bump.commit_and_land` / `landed` take the parity word. `bin/ratchets-bump` skips a
  consumer's `parity` rows when the library diff from its pin to the tag touches only paths of class `inert` in
  `consumers/bump-classes.tsv` (the web page, release and bump tooling, the library's own tests and self-gate: code no consumer gate
  runs); it prints which path set decided and the commit message says the parity was skipped, not passed. The pin step, the `before`
  rows and the `check` rows still run. Any `run` path, an empty or unreadable diff, or no class table keeps the full parity; a path
  in no class refuses that consumer (exit 2). The table is first-row-wins; `test_bump_paths` fails on an unclassified tracked path, a
  dead row, or a `run` module importing an `inert` one. Cause: a release that changed only the bump tooling cost a consumer an hour of CI parity.
### v0.27.0

- BREAKING: `bump_cli.bump_all` gained the keyword `owner` (default empty), and `bump_host.RunnerHost` takes the process's `pid` (no caller outside `bump_cli` and `release_cli` builds one). One bump per consumer at a time, one owner per pin: a
  consumer row may carry `owner TEXT`; `bin/ratchets-bump` prints it and refuses the row unless called with `--owner TEXT` (or
  `RATCHETS_BUMP_OWNER`), a row with no owner takes any caller. A lock per consumer (`bump_lock`, `~/.cache/ratchets-bump/locks/<consumer>`:
  a directory made atomically holding pid, host, tag, start, owner) is taken before the worktree is made and released on every exit
  path; a live holder refuses the bump (exit 1, naming it), a holder whose pid is dead on this host is reported and taken over, one on
  another host or with no record refuses. Incident 2026-12-21: two sessions each made a bump worktree for one consumer at once.

### v0.26.4

- Fix: `jvm_gate` compiles on Python 3.9 again (v0.26.1 to v0.26.3 had an f-string with nested quotes, 3.12+ only; a consumer on 3.9
  refused the bump). CI's `python-floor` job compiles `python/` under 3.9 so it cannot ship again. Additive, no break.
- `bin/release TAG` (`release_cli`, `release_gate`): the one way a release tag is made. It refuses (exit 1, every reason said; exit 2 when git or gh
  did not answer) unless HEAD is origin/main's, `version.py` and the changelog's newest heading say the tag, the tag exists nowhere, and the
  commit's own CI is completed success in every workflow; then it makes the annotated tag (message: the commit's title) and pushes it. CI's
  `release-tag` job runs `bin/release --check-tag` on every pushed `vX.Y.Z` tag, so a hand-made tag with a stale `version.py` is red at once
  (v0.26.2). Additive, no break.

### v0.26.3

- BREAKING: none. `python/ratchets/version.py` says 0.26.3: v0.26.2 was tagged with the version still 0.26.1, so its CI was red
  (`test_the_version_is_the_changelogs_newest`) and `bin/ratchets-bump` refused it. Use v0.26.3, not v0.26.2.

### v0.26.2

- BREAKING: none (additive). `jvm-quality-exceptions` names an exception table for the JVM quality rows (dated rows `kind key added why limit`: a kept key is held at its
  limit and never reaches `quality/baselines/jvm-quality.tsv`; none by default). The library's own 18 fixture rows (16 value-class-lambda, 2 test-clone-lines) are rows of
  `quality/jvm-exceptions.tsv`; four boolean parameters of its own Scala became enums (212 -> 190 baseline rows).
### v0.26.1

- BREAKING: none. `sbt measureSelf` runs its three measures in order (the quality rows read the effect sites the first writes; v0.26.0 raced them and
  its CI `ratchets` job was red) and reads the main classes only for the list-append rule. v0.26.0 is otherwise this release.
### v0.26.0

- BREAKING: none (additive). The library's own Scala is under its own gates: `python3 -m ratchets.jvm_gate check|update` judges the rows
  `sbt measureSelf` (`jvm/build.sbt`, `bin/measure-self`) writes to `target/self/` (QualityReport, EffectSites and CouplingReport over the
  library's own `jvm/src/main/scala`, rules in `quality/baselines/`) against `quality/baselines/jvm-quality.tsv` and `jvm-coupling.tsv`
  (frozen, only falling; no trailer admits a row; settings `jvm-quality-rows`, `jvm-quality-baseline`, `jvm-coupling-rows`,
  `jvm-coupling-baseline`). `bin/ratchets` runs the measure first and the gate after it; the `ratchets` CI job installs java and sbt for it.
  `sbt/RatchetsExport.scala` writes a source path relative to `ThisBuild / baseDirectory` also when sbt's own build root lies below it.
  The web page's tab of the library itself reads `this is the library: <its tag>` (or its commit), not "not on the library".
### v0.25.2

- BREAKING: none. `ExemptionSlackReport` no longer throws when a repository names no controller: the measure rules allow the three
  controller rows to be absent ("all three or none"), and the controller side is now the pure `ExemptionSlack.controllerSide`
  (no names: no controller, no seam, no preface; named: the same checks as before). Movies' weekly coupling-exemptions slack job had
  died on it before writing anything.
### v0.25.1

- BREAKING: none (the web page only). Every per-kind row opens into one sub-row per programming language (same columns, summed over that
  language's rows), and a per-language table follows, each language opening into its kinds. A row's language is its file's extension
  (`web/src/language.ts`, the one map); a package or module-edge row is `JVM`; a row with no file takes the language its gate or table
  names (`shell gate`, `py-quality-baseline.tsv`); else `unknown`, never dropped (the sums equal the kind's totals, tested). Per-kind rows
  start collapsed; a language whose remaining is exactly 0 is folded, more than 0 or not measured is open.
### v0.25.0

- BREAKING: none (additive; no rows move without the new rows). `Coupling`: a `module-foundation` row in the consumer's exemption table
  (`module-foundation<TAB>module<TAB>exempt<TAB>owner<TAB>why`, one exact module, no `*`) leaves the edges INTO that module out of the
  `module-edge` baseline rows (the report's module matrix still shows them); a row naming no module of the code is an error. A `ce`
  row (`ce<TAB>package<TAB>limit<TAB>owner<TAB>why`, one exact package) is one package's reason for its frozen `ce` row past the
  new-package limit: the measure never reads it, the results artifact and the page count it as that row's exception.

### v0.24.9

- BREAKING: none. The web page says "no commit that old" for a point the repository is too young for, not "not measured".

### v0.24.8

- BREAKING: none for rows, verdicts and baselines. The results artifact holds `ce` to the coupling measure's `new-package-ce` limit, so its
  `past_limit` lists only the packages past it (core's 175 `ce` rows: 6), not every package. The web page reads a coupling exemptions
  table (`kind pattern exempt owner why`) as an exception table, not a baseline (core's `root`, `ce-foundation`, `package`, ... rows
  showed as frozen and remaining), and derives remaining from a baseline's rows past the kind's limit only.

### v0.24.7

- BREAKING: none. The web page shows 0 remaining (derived) for a kind some gate counts when the commit's baselines hold no row of it.

### v0.24.6

- BREAKING: none. The web page derives remaining from the committed tables also where a results artifact written by a library before 0.24.5 holds
  no `past_limit` for a kind with no limit row (a gate that could not measure stays "not measured").

### v0.24.5

- BREAKING: none. The results artifact: a kind with no `limit` row is a frozen kind (`baseline_ratchet.ANY_NEW`), so its `past_limit` is every
  measured row, no longer null (core's `ce`, `family`, `foundation`, ... showed "not measured"). The web page counts frozen rows as remaining
  (only exception tables are subtracted) and, where CI kept no results for a commit (a day or week ago, a project with no artifact), derives
  remaining from that commit's committed baselines and exception tables, marked `c` and labelled "derived", never presented as measured.
  The page keeps its last state on disk and, while the machine is busy, still reads CI's results (only local measuring waits).

### v0.24.1

- BREAKING: none. The results artifact: a gate's kinds are its baseline's only (a shared exception table no longer adds its other kinds
  to every gate: core's 20 gates each listed ~16 kinds of `exceptions.tsv`); `exceptions.rows` carries the whole table, which the web
  page reads for its exception counts.

### v0.24.0

- BREAKING: none (additive). `bin/ratchets-web-install` installs a release (`git archive` of the tag into `~/.local/share/ratchets/web/<tag>`, an atomically repointed `current`
  link, its own `library.git` for the release tags; `--ref`, `--upgrade`), so the units never name the working tree; CI sets node up for the ratchets job too, which runs
  the JS gate over `web/`.

### v0.23.0

- BREAKING: none (additive). The results artifact: `python3 -m ratchets.results` writes one versioned JSON (schema
  `ratchets-results` version 1) per commit from the rows the gates already measured (`RATCHETS_RESULTS_DIR`: every baseline gate records
  its judged rows, `measured_rows.py`) and from a JVM build's exported row files (`--gate`); `ratchets.version.VERSION`. The web page reads
  the artifact's JSON (it read a zip of tables no consumer uploaded) and shows a "measured in CI" table per project.

### v0.21.0

- BREAKING: none (additive). The web page (`web/`, with each project's pinned library version and an overview tab, `bin/ratchets-web-install`), the library's own JS gate over it (`quality-language js`
  in `ratchets.tsv`, `web/ratchet-areas.tsv`, `quality/js-quality-baseline.tsv`, held by `bin/ratchets`), and its tests in `bin/test`.

### v0.20.0

- BREAKING: signatures only, every caller still works: `gate_run.arguments` gains the optional trailing `rows_out`.
  Addition: `shell_gate`, the shell gate as a CLI (`python3 -m ratchets.shell_gate check|update [--root DIR] [--range A..B]...
  [--rows-out FILE]`, and `rows [--root DIR]`: every measured row, nothing judged), the behaviour core's `bin/shell_gate.py` and movies' `shell_gate.py` had, generic: settings `shell-baseline`
  (default `quality/shell-baseline.tsv`), `shell-roots` (`.`), `shell-skip` (a regex over a path; default self-tests and fixtures),
  `shell-limits` (`kind=N` words; defaults 150 / 10 / 50 / 4) and `shell-exceptions` (a dated table, none by default); the baseline's
  `floor<TAB><baseline>:shell-scripts<TAB>N`. Rows past a limit are frozen and only fall, a row added or raised or a limit raised is
  refused whatever a commit says, a fall is refused until `update` records it, no script or no baseline is exit 2. The library's own
  `bin/ratchets` runs it over `bin/`. Ported from core: `python/tests/test_shell_gate.py`.

### v0.19.0

- BREAKING: the Python family measure has ONE rule set. The SPELLED (core's) and STRUCTURAL (movies') dialects are gone, with
  `family_python.Dialect`, `SPELLED`, `STRUCTURAL`, `ScopedResolver`, `imported_by_name`, `module_of`, `line_tokens` and `--dialect`
  (a consumer drops the argument: core's `bin/python_families.py` and movies' families call). Every public function that took a
  `dialect` loses the parameter (`family_python.measure`, `types_of`, `resolved`, `is_logic`, `logic_nodes`, `read_children`,
  `is_abstract_method`, `abstract_member_count`, `field_annotations`, `wrapped_names`, `bases_written`, `is_production`;
  `family_python_run.measure(sources, library)`). The rules (design doc `family-rules-unification-2026-12-21`): Protocols
  implemented unnamed where their source is seen; `...` / `raise NotImplementedError` / valueless annotations abstract; `@final`,
  Enum, NamedTuple, TypedDict no root; dunders and docstrings no part of a helper; logic located by column; annotations and plain
  unary operators no logic; a def nested in a method over a limit is the class's finding; a class in a function is `outer.Class`;
  every annotated field a wrapped type; bases resolved by the one class of that name, else the same file's, else the import graph's;
  `*_harness.py` is test code; one family per clone. Measured on movies, core and agentctl it moves no baseline row.

### v0.18.0

- BREAKING: signatures only, every caller still works: the library's own code is now clean under its strict pyright gate (`py_types`),
  and six annotations widened or tightened to the truth: `gate_run.arguments`, `gate_run.main` and `gate_run.main_languages` take
  `doc: Optional[str]` (a module's `__doc__`), `design_check.scanned_of` takes `Mapping`s, `bump_plan.json_list` returns
  `Optional[List[Any]]`, `family_python.after` takes `Union[ast.expr, ast.stmt]`. Also `Dict` / `Optional` were missing from
  `family_python`'s imports (annotations only, never evaluated) and `naming_lint` now runs in the library's own `bin/ratchets`.

### v0.17.0

- BREAKING: signatures only, every caller still works: `gate_run.arguments`, `py_quality.spec_for` and `.ratchet_of_gate`,
  `py_types.ratchet_of_gate` gain optional trailing parameters.
  Additions, each opt-in with the old behaviour as the default: `py_quality` reads the registry settings `python-extra-rows` (a
  command whose stdout is more quality rows: a consumer's families, every family frozen and no trailer admits a rise of one, the
  `family` limits written) and `python-strict-files` (a command listing files that may have no row past a limit, `check` only), and
  gains `report` (the worst rows of each kind as markdown, nothing judged). `py_types` gains `check --paths FILE` (only the listed
  files are type-checked; every other file keeps its baseline row, the floor still counts every tracked file; `update --paths` is
  refused) and the setting `pyright-python-env` (a command whose last stdout line is a directory put first on pyright's PATH, for the
  imports a pinned virtualenv resolves; `Pyright.using`). `py_sources.all_paths` and `read_all` list and read every tracked Python file,
  self-tests too. `tool_process.SubprocessRunner` reads `sys.stdout.buffer` when it tees,
  not when it is built. Also `pyright-skip-markers` (path fragments, self-tests `_test.py`: a tracked file holding one is neither checked nor held
  by `py_types`) and `family_python_run.measure(..., library)` / `--library DIR` (the directory whose imports resolve for the
  structural families, as `imports.graph`'s `library`).

### v0.16.0

`family_js_run --areas` reads only the sources some area holds: a checked-in vendored bundle no area names (a dashboard's
`.yarn/releases/*.cjs`) made junk families with duplicate ids. New `held_by_an_area`; no signature changed.

### v0.15.0

- BREAKING: `family_python_run.text_of` and `.summary` (a day old, no consumer yet) moved to `family_rows`; otherwise additions.
  The JS/TS/Svelte half of the family measure: `family_js` (the facts of `node/js-quality/family_facts.js`
  as `TypeDef`s; two DIALECTS, `ESTREE` and `TYPESCRIPT`, each the rules of the consumer that measured JS/TS families before the
  library: estree facts resolved by name there, TypeScript-compiler facts with scoped ids resolved in the reader here, a clone group
  counted in every family it spans there and in one here, jscpd's clone groups here, a function belonging to a type from its first
  line there and from the next here) and `family_js_run` (`python3 -m ratchets.family_js_run --root DIR --dialect estree|typescript
  (--areas FILE | --production-files FILE [--test-root PATH]...) [--functions-tsv FILE] [--clones tokens|jscpd] [--rows OUT]`; node
  and the pinned tools through the toolchain, the function measure of `functions.js` over the member files). New node scripts
  `family_facts.js` (readers `family_estree.js`, `family_typescript.js`), `family_functions.js`, `family_clones.js`;
  `clones.js` gains `findTextClones`; `Toolchain.run_script` and `script`; `families.measure` takes an optional clone `Finder`;
  `family_rows` gains `text_of`, `summary` and `guarded`, which `family_python_run` now shares.

### v0.14.0

- BREAKING: signatures only, every caller still works: `design_measure.modules_of`, `design_languages.python_modules` and
  `mobile_modules`, and `nosync_measure.rows` gain optional trailing parameters (`sources`, `cache`). New `measure_cache`:
  a measure of one file is kept under `$RATCHETS_MEASURE_CACHE` (unset = off, the old behaviour), keyed by the file's text and a
  digest of the library's own code, so a process that reads the same text under the same library reads the answer. Used by the Python
  design modules (`design_check`, `naming_lint`), the Swift/Kotlin modules (kept for the whole set of texts) and the no-`synchronized`
  counts. `parity verdicts` now sets it to a directory of its run for its judges: every judge call measures the whole of one
  checkout, so ~410 calls measured the same 661 Python modules and 4800 JVM sources 410 times (measured 2026-12-21 on movies:
  one call, four judges, 33.9 s without, 10.6 s with the cache warm, the judges' output byte-identical). A side without this
  release (the pinned one) measures as before.

### v0.13.1

- BREAKING: none (additions). `py_types errors [--root DIR]` lists every strict error as `path:line: message  [rule]` (agentctl's
  `typecheck.py --errors`); `pyright_run.Diagnostic` carries `line` and `message` (defaults 0 and "").

### v0.13.0

- BREAKING: none (additions). `py_types`, the strict typing gate: strict pyright over the tracked Python under `pyright-roots`, per file
  (or `module`), annotation debt (`pyright-debt-kind`, default `pyright`) frozen and only falling, every other rule (`pyright-other`)
  at zero with no row; `pyright-trailer` names the trailer that admits a debt rise (none by default). The pinned pyright (1.1.414)
  is the library's own `node/pyright/` package, installed once per lock under `$RATCHETS_TOOL_CACHE` (`pyright_run`; hidden-directory
  and extension-less files staged into a scratch directory; PYTHONPATH dropped). New settings `pyright-baseline`, `pyright-config`,
  `pyright-roots`, `pyright-key`, `pyright-debt-kind`, `pyright-trailer`. Replaces the copies in core (`bin/python_types.py`,
  `bin/pyright_run.py`), agentctl (`quality/types_gate.py`, `quality/typecheck.py`) and movies' `scripts/py-quality/pyright.py`.

### v0.12.0

- BREAKING: none (additive). The Python half of the family measure: `families` (the pure measure over `TypeDef`s: clones, concepts,
  bypass, over-limit, drift, the score; `Rules.one_family_per_clone`), `family_rows` (rows, ranked report, `family` explain lines, the
  families kept on purpose), `family_python` (the `ast` extractor, one reader with two dialects, `SPELLED` and `STRUCTURAL`, each the
  rules a consumer's earlier copy read; one rule set since v0.19.0) and `family_python_run` (`python3 -m ratchets.family_python_run --root DIR --dialect ... [--rows
  OUT] [--merge ROWS --out OUT]`). `clone_groups.Token` may carry columns (`(text, line, column, end column)`) and a `Copy` then knows
  where it starts and ends (`start_column`, `end_column`; 0 without them).

### v0.11.2

- BREAKING: none (no API change). A declared data table holding a call that runs something (`Seq(Files.readString(path))`) is no
  longer measured as data: only a capitalised constructor or collection factory, a method chained on data, or a value factory over
  literals (`Duration.ofSeconds(5)`) is data. Every data table of the two consumers still reads as data.

### v0.11.1

- BREAKING: none (no API change). `EffectMeasures` reads the effect-rules table once per run (it read it twice); rows unchanged.

### v0.11.0

- BREAKING: none (additions only): the JS/TS quality gate serves a Svelte repository too. A SCOPED areas file (kinds `production` /
  `report`, `!glob` path exclusions, `alias` rows; README, "The file-level quality gates") measures `.svelte` files, one coupling
  graph, and holds `parameters`, `fanout` and `distance` rows in the js baseline; a family row is held wherever it lies
  (`Spec.held_everywhere`, `baseline_ratchet.held_row`). New functions `js_quality.scoped_spec_for`, `scoped_production`, `scoped_limits_json`,
  `is_scoped`; the node package gains `svelte` and `svelte-eslint-parser` (the lock key changes: one reinstall into the tool cache) and
  pins `minimatch` past GHSA-g3hv-75wg-m249. Other areas files measure and judge exactly as before (movies' rows, byte for byte). Measured against the dashboard's own report and ratchet on a read-only clone
  (2026-12-20): measured rows identical at its newest 40 commits, verdicts equal on the 15 newest ranges (an older baseline lacks the
  `parameters` or `family` limit rows, which the library refuses with exit 2).

### v0.10.0

- `bin/ratchets-bump` (above): one command moving every consumer to the latest release or a given one, judged by each consumer's
  own parity, checks and landing, from a local consumer table. New modules `release_tags`, `bump_table`, `bump_plan`, `bump_run`,
  `bump_cli`; an addition to the API, no break.

### v0.9.0

- BREAKING: none for a caller (the API snapshot is unchanged). The tracked tree carries no consumer name: `bin/check-private-names`
  reads its patterns from a list outside the repository (see Checks) and exits 2 without one; the consumer parity workflows and
  expected-diff tables left the library (each consumer keeps its own, passed to `bin/parity --expected FILE`). The `consumers/`
  workflow files are gone, so a consumer copies its own parity workflow from its repository.

### v0.8.1

- The `mixed` and `clock-reads` measures take five shapes the way a consumer's fork learned to on 2026-12-20, each a false
  positive the library still counted (jvm/src/test/.../falsepositivefixture, a pair per shape). Always on (rows only fall;
  a consumer without task armers, reread markers on clock reads or such matches sees none move): a task armer's member
  called on a production subtype of its owner is that member; `// reread: <why>` leaves out a clock read as it leaves out a
  repeat read; a match on a constructor val typed by the source's own data enum is dispatch. Opt-in, because they move
  the effect sites file even where no row moves: effect-rules `site-rule<TAB><rule><TAB>why` rows, `typed-thunks` (a
  `Function0` applied on a field evaluates only the constructor thunks of that field's result type),
  `bridged-task-bodies` (a task's body is found behind an `$anonfun$adapted$` bridge) and `built-lambdas` (a bare lambda
  a method builds is that method's code, never a constructor's whose lines span it).

### v0.8.0

- Opt-in file-level quality gates ported from a consumer's own (2026-12-20), none of them measured without a `quality-language`
  row: `file_quality` (Swift and Kotlin through a pinned lizard: cognitive, cyclomatic, function and file lines, clone groups,
  generated blocks left out; Nix, Terraform and Twirl markup: file lines and clone groups) and `js_quality` (the library's node
  package under `node/js-quality/`; `extra-rows` for what it does not measure). New settings `quality-language-unadmitted` and
  `lizard-version`; the Python quality gate leaves another enabled language's rows of the shared exception table to that language.
  README, "The file-level quality gates". Not ported: the JS/TS family measure and the Twirl inline-script pass (a consumer plugs
  them in through `extra-rows`), and the dashboard fork's Svelte, `!glob` exclusions, `alias` rows and `exemptions.tsv`.

(v0.7.0 and v0.7.1 were never tagged: no consumer pinned them; v0.8.0 is the next release after v0.6.2.)

### v0.7.1

- BREAKING: none for a caller; the gate judges the range since the last green commit, so this section repeats v0.7.0's note (`QualityReport.main` gained `--collaborators`).
- `repo-decisions` is opt-in: an effect-rules table with no `repository` row leaves the measure off (no rows, no floor) instead of refusing the run.

### v0.7.0

- BREAKING: none for a caller (the snapshot line of `QualityReport.main` gained the `--collaborators` flag; the guard reads a changed line as a break, so the minor moves).
- Four opt-in measure rows, each off or today's behaviour without the row (a consumer that gives none sees no change):
  `id-name` (an exact parameter or field name that is an entity's id though it does not end in `Id`, a slug: the `string-id`
  measure counts it), `test-tree` (a source tree such as `src/it/scala` beside `src/test/scala` that holds test code: the test
  clone, point-marker and family measures read it), `test-method-lines` (a line limit: `QualityReport` adds the
  `test-method-lines` rows, every test method past it), and `parameters-rule` (`dependencies`, the default, or
  `collaborators`: a class constructor whose every parameter is a collaborator by the `--collaborators` table counts no
  `parameters`, one data parameter and it counts them all; `QualityReport --collaborators <in>` is required with it).

### Unreleased

- `api_guard` (`api-snapshot.txt`, checked by `bin/ratchets`): a snapshot of the public Python API (module functions, classes and
  signatures) and of the JVM entry points and their flags (v0.32.0: and every public Scala member). A line of the base commit's snapshot that is gone or changed needs a newer
  version whose breaking part moved (the minor while 0.x) and a `BREAKING:` line in its section here. It would have refused v0.6.0's
  `gate_run.judge(scanned: int -> Mapping)`, which shipped without an announcement. No compatibility shim: `judge` has one caller
  outside the library (a consumer's own types gate), already adapted.

### v0.6.2

- Python design measure: constructing or raising an exception class (`subprocess.CalledProcessError(...)`, a name ending in
  `Error`, `Exception` or `Expired`) is no effect; only a call that runs a process counts. Ported from a consumer's fork's
  a3550861b43 (2026-12-20), which came after v0.6.0's parity measurement. A consumer whose Python builds such an exception sees
  its `effect` row fall (the exemption row for it is struck).

### v0.6.1

- v0.6.0 did not compile under a consumer's flags: `DataTables` matched scalameta's `Parsed` on two cases, which
  `-Ycheck-all-patmat -Werror` refuses. It now parses through `MethodMeasures.parse`. The library's main sources now
  compile under the strictest consumer's flags (an sbt-tpolecat set and `-Werror`), so a warning fails here first.

### v0.6.0

- Settings ported from a consumer's fork, each off by default (a consumer without the row measures as before):
  `infrastructure<TAB><package><TAB><why>` rows of the layer table (a repository's own shared helpers judged as the JDK's
  concurrency types: never a collaborator, a field of one is state); the `abstractness` measure row (`types`, the default, or
  `collaborators`: A over the collaborator types only); the exemption table read in the one exception model's shape
  (`kind key added why limit|exempt`) beside the older `kind pattern limit|exempt owner why [added]`.
- Profiles `mongo-scala-driver`, `play`, `play-ws`, `akka`; `driver-run` owner globs and left-out method names.
- Effect rules: `adapter-by-shape<TAB>port-with-io<TAB>why` makes a top-level type implementing a production port and doing IO
  itself an adapter wherever its source is (beside the `adapter` globs).
- Effect rules: `site-rule<TAB>typed-thunks|bridged-task-bodies|built-lambdas<TAB>why` (v0.8.1, none by default) make the
  effect sites follow a call more precisely (MixedEffects.SiteRule).
- Opt-in `construction-io` measure: `EffectSites` writes the construction sites to an optional third file, and QualityReport's
  `--construction <file>` adds a row a type whose body (constructor, static initialiser, trait body) reaches IO.
- Opt-in data tables: `quality/baselines/quality-data-tables.tsv` (`table<TAB><path>:<Owner.member><TAB><added><TAB><why>`, the one
  exception model) declares object vals kept as Scala literals; one read as data is no method and its lines are not its source's
  (`data-table` rows), one that is not a `not-data-table` row. No file, no rows. `ratchets.config.ExceptionTable` reads the model's rows.
- Opt-in `hand-json` measure (JSON read by hand instead of decoded: lookups, node matches, raw decodes, kept parses), its names
  profile data (`json-*` rows); the `play-json` profile enables it. No profile naming `json-lookup`, no rows.
- Opt-in ports' decorators (`port-bare-impl`, `private-transport`, `port-subclass-client`): `port` rows of
  `quality/baselines/port-rules.tsv` (`port<TAB><trait> <variant>...<TAB><base><TAB><transport>...<TAB><fake>...<TAB><Type.constructor>...<TAB><why>`)
  register a port; its implementations must extend the forwarding base. No file, no rows.
- The design gate is a superset of the one a consumer repository ran on its own: `design-languages` enables `scala`, `swift`,
  `kotlin` and `js` beside `py`; `design-source` rows say which files; `design-modules js` names a consumer's JS extractor;
  `design-introductions` and `design-split-credit` turn on the introductions and the split credit (README, "The design gate over
  several languages"). `python-extensionless yes` reads a repository's command-line tools (no extension, a python `#!` line) as
  Python in both Python gates. `check --languages` holds a subset. `gate_run.judge` takes the `scanned` counts as a mapping
  (`{"python-files": n}`), one per language read. Defaults are today's behaviour: a registry with none of the new rows
  measures, judges and writes exactly what v0.5.0 did.

### v0.5.0

- The JVM measures name no consumer and no framework in code. Framework knowledge moved to profiles (above); a consumer's
  layout moved to `measure-rules.tsv` rows: `excluded-module` and `test-kit-module` (were `common_test`/`quality`),
  `wire-module-suffix` / `wire-path-contains` / `wire-path-suffix` (were `_endpoints`, `/endpoints/`, `Endpoints.scala`),
  `not-entity-id` (was `instanceId`), `total-get-holder` (was `SerialRunner`). A repository without these rows gets the JDK's
  knowledge and no layout: a consumer must add the rows that reproduce its rows (a consumer's library-parity run shows none differ).
- `EffectSites` takes `--measure-rules`. `CouplingAnalysis.graph`, `Coupling.Collaborators.classify`, `QualityReport.measureAll`,
  `productionSources`, `TestClones.testSources`, `MethodMeasures.methods`, `PartialCalls.of` and `TypedIds.of` take the rules.
- `bin/check-private-names` also refuses consumer-layout names in library code (the `code:` lines of the private list).

### v0.4.2

- Every `bin/` script starts `#!/usr/bin/env bash` (NixOS builders have no `/bin/bash`); `test_shebangs` fails for any that does not.
- The baseline header and the refusal hint of `py_quality` / `design_check` state what the consumer's `quality-unadmitted` /
  `design-unadmitted` settings say, not a fixed "no trailer raises a row". A consumer's baseline header therefore changes on its
  next `update`: an intended parity diff (comment lines only, no row).

### v0.4.1

- `quality-unadmitted` / `design-unadmitted` settings: the kinds the Python gates refuse a rise of whatever trailer a commit
  carries. The defaults are the old hard-coded sets (every quality kind; the design gate's Naming and Design kinds), so a
  consumer without the rows is unchanged; `none` hands every kind to its trailer; an unknown kind is exit 2.

### v0.4.0

- `Coupling`: a `ce-foundation` row in the consumer's exemption table (`ce-foundation<TAB>package<TAB>exempt<TAB>owner<TAB>why`, one
  exact package a row, no `*`) leaves that package out of every package's Ce, the `ce` baseline rows and `Ce pkgs` report column.
  `ce` (class references, so I and D) and Ca are unchanged. A row naming no package of the code is an error. No rows = the count
  of v0.3.0; the baseline header's `ce` line and the report's limits note say so (a header-only difference for a consumer
  without rows).

### v0.3.0

- `jvm/`: the measures moved from a consumer's project sources and quality module, parity-checked over every measure output.
  The only difference by design: a collaborator's why-example and an exemption-slack example are chosen by sorted class name.
- `ratchets.parity`: an expected-diff row's line may hold tabs (a measured TSV row).
- `sbt/RatchetsExport.scala`: `ratchetsExportTest`; `ExportedModule` and its reader moved to `jvm/`.

### v0.2.2

- `bin/parity` (`ratchets.parity`, `ratchets.parity_run`): the parity harness above (the consumers keep their own
  expected-diff tables and workflows).

### v0.2.1

- `sbt/RatchetsExport.scala`: the `ratchetsExport` task and `RatchetsExport.read` (format above). Proven against both
  consumers: their coupling tasks reading the export give byte-identical outputs to reading Zinc directly.

### v0.2.0 (API changes; no consumer pins v0.1.x yet)

Effects are injected: nothing but the leaf modules touches a file, git, the network or the environment.

- `config.load(files, root, env)` (was `load(root=None, env=os.environ)`): reads through `Files`, the environment is the caller's
  (`tool_process.environment()`), no per-process cache. A run loads once and hands the `Config` down.
- New `checkout.Checkout(files, repo, registry)`. `baseline_ratchet.check|run(.., checkout)`, `update_saying_rises(spec, rows, files)`,
  `unjustified_growth(.., repo)`, `file_text|baseline_rows|exception_text|read_baseline(.., files)`; `gate_run.judge(.., checkout)`;
  a gate's `ratchet(git, checkout, command, ranges)`. `baseline_ratchet.checkout_repo` is gone.
- `drift.check(expected, registry, ranges, files, repo)`, `drift.expected_text(spec, rows, files)`, `drift.unclassified(.., files)`
  (a base git lacks is a `ValueError`, not `CalledProcessError`).
- `freshness.check(files, git, measured, rules)`; mtimes are seconds (`Files.mtime`).
- `gate_base.gate_base(after, branch, repo, passed_heads, ...)` over a `GitRepo`; `github_passed_heads(http, ...)` over the new
  `tool_http.Http` (`UrllibHttp`, `FakeHttp`); `passed_heads_from(env, http, ...)`.
- `trailers`: `repo` is required (no checkout default); `misplaced(message, keys, repo)`, `refusal(text, keys, repo)`,
  `lint(ranges, repo, registry)`, `plumbing_only(paths, plumbing)`; `known_keys()` and `plumbing()` are gone (read `registry.trailers`
  / `registry.plumbing`).
- `exemptions`: `text_of|read|keys(files, table)` (no default table), `refusals(.., repo=)` (needed with ranges),
  `problems(files, ranges, kinds, table, repo)`; `design_table` is gone (use the registry setting).
- `tables.check(registry, files, repo, ...)`, `tables.measured_rows(paths, files)`; `rules_table.load(files, table)`,
  `with_defaults(files, text)`; `imports.graph|resolve|in_library(.., library)`, `py_measure.measure(sources, library)`,
  `design_measure.modules_of(trees, added, library)`; `scala_names.modules|support_trees(registry)`, `production(path, modules)`,
  `scala_files|sources|support_sources(files, ..)`; `sleep_rule.check|problems(.., files, registry, repo)`;
  `table_cli.main|measured_main` take `files`, `rows_main` also `repo`.
- `tool_process` and `tool_git` are declared adapters (the process and git leaves); `tool_process.environment()` is new.

License: MIT.
