# RimWorld Mod List Validator

A CI-driven validator and optimizer for RimWorld mod profiles. The goal is to determine whether a selected mod profile can load and survive repeatable gameplay checks, identify problematic mod interactions, and build the largest useful working set from a pool of candidate mods.

> **Project status:** static profile analysis and anonymous Steam Workshop ingestion are implemented: package-ID mapping, SteamCMD downloads, About.xml verification, content hashes, RimSort Community/User rules, dependency checks, four-tier sorting, and cycle-aware rule resolution. Live RimWorld execution and runtime compatibility testing remain later milestones.

## Steam Workshop ingestion

A CI workflow can now ingest a profile without a user-provided Mods folder. It downloads the current RimSort-compatible SteamDB, resolves package IDs to Workshop Published File IDs, uses anonymous SteamCMD to download public items, verifies each downloaded About.xml and optional PublishedFileId.txt, records SHA-256 content hashes, and runs static analysis. See [docs/workshop-ingestion.md](docs/workshop-ingestion.md) and the **Steam Workshop profile ingestion** workflow under GitHub Actions.

The workflow requires a ModsConfig.xml committed to the repository. It does not require a Steam account or user-supplied mod directory. Private or otherwise unavailable Workshop items are reported and cause the ingestion job to fail rather than silently produce a partial profile.

## Implemented now

A Python 3.11+ CLI can import ModsConfig.xml, scan installed mod folders for About.xml, apply the RimSort Community Rules snapshot and optional user/Steam databases, and create a cycle-aware proposed order. It runs without launching RimWorld or requiring Steam credentials.

```bash
python -m pip install -e .
rimworld-mod-validator analyze-profile ModsConfig.xml \
  --mods-dir "/path/to/RimWorld/Mods" \
  --mods-dir "/path/to/steamapps/workshop/content/294100" \
  --algorithm topological --output report.json --format json

# Run the checked-in synthetic cycle example:
rimworld-mod-validator analyze-profile examples/static-profile/ModsConfig.xml \
  --mods-dir examples/static-profile/mods \
  --community-rules examples/static-profile/communityRules.json \
  --algorithm rimpy --format json --output report.json

# Alternative alphabetical-priority ordering:
rimworld-mod-validator analyze-profile ModsConfig.xml --mods-dir "/path/to/mods" --algorithm rimpy

# Refresh the bundled CC0 community rules snapshot:
rimworld-mod-validator update-community-rules
```

The candidate resolver still distinguishes hard exclusions, alternatives, overrides, and informational overlaps. The new static analyzer separately diagnoses dependencies, ordering and declared incompatibilities. A cycle is handled by rejecting the lowest-precedence conflicting edge with a cycle path in the report; the analyzer does not silently remove mods. See [implementation details](docs/implementation.md) and [RimSort/RimPy parity](docs/rimsort-parity.md).

## Design direction

Build this as a layered system rather than a single launch-and-grep script:

1. **Static preflight** — read ModsConfig.xml and each mod's About.xml; check duplicate package IDs, missing dependencies, supported game versions, load-order rules, declared incompatibilities, and content/assembly overlaps.
2. **Candidate selection** — solve for a maximum-cardinality or maximum-weight feasible subset under known dependencies, incompatibilities, user priorities, and validation budget.
3. **Startup smoke test** — start the selected RimWorld build with a deterministic quickstart and capture startup/Def-loading diagnostics.
4. **Live gameplay scenarios** — use Pickle to exercise the actual game UI and simulation: main menu, in-game tabs and dialogs, world/map generation, safe world events, pawn orders, construction blueprints, and save/reload.
5. **Live inspection and orchestration** — use RimBridgeServer/GABS for game state, mod configuration visibility, operation journals, adaptive diagnostics, and optional profiling.
6. **Compatibility discovery** — use constrained pairwise/t-way test plans plus dependency-aware bisection to discover individual and higher-order incompatible combinations.
7. **AI test planning** — select approved scenarios and benchmarks from a checked-in catalog; validate the generated run plan before execution.
8. **Reporting and learning** — classify logs, retain raw evidence, explain exclusions and known conflicts, and version runtime findings by exact game/mod/scenario hashes.

## Why GitHub Actions is viable

The RimWorks/mod-ci project already provides reusable workflows for building a RimWorld game image and running Pickle against a live game in a container. This gives us a practical online-first path on GitHub-hosted Linux runners. See [CI feasibility](docs/ci-feasibility.md) for credential, platform, and reproducibility constraints.

## Existing projects to build on

- [Pickle](https://github.com/RimWorks/Rimworld-Pickle) — live-game Gherkin scenarios, UI interactions, simulation assertions, screenshots, JUnit and HTML reports.
- [Quickstarts](https://github.com/RimWorks/Rimworld-Quickstarts) — deterministic quicktest worlds with JSON/JUnit verification and startup log checks.
- [RimBridgeServer](https://github.com/pardeike/RimBridgeServer) — live game inspection/control, JSON/Lua scripts, log/operation journals, optional Dubs Performance Analyzer integration. Use the released mod and SDK rather than copying the server.
- [GABS](https://github.com/pardeike/GABS) — process lifecycle and MCP bridge orchestration for AI clients.
- [RimSort Community Rules Database](https://github.com/RimSort/Community-Rules-Database) — community load-order rules, released under CC0.
- [RimWorld Mod Manager](https://github.com/Kansikoru/rimworld-mod-manager) — dependency/load-order checks, log analysis, override diagnostics, and dependency-aware broken-mod search.
- [RimManager](https://github.com/SalehBusbait/RimManager) — pre-release manager with deterministic sorting and assembly-level conflict analysis.
- [RimTest Redux](https://github.com/ilyvion/rimtest-redux) — in-game unit tests for mod authors; complementary to whole-list integration tests.
- [BetterModSort](https://github.com/Yan-Zero/BetterModSort) — LLM-assisted load-order suggestions informed by observed game errors.
- [NIST ACTS](https://csrc.nist.gov/Projects/automated-combinatorial-testing-for-software/acts-library) — candidate tool for constrained t-way covering-array generation.
- [Google OR-Tools](https://developers.google.com/optimization) — candidate .NET solver for maximum-weight mod selection and constrained test scheduling.

The recommended division of responsibility and integration/rewriting decisions are in [research notes](docs/research.md). The proposed optimizer and AI planner are specified in [selection and orchestration](docs/selection-and-orchestration.md).

## Proposed repository layout

```text
.github/workflows/       GitHub Actions entry points
docs/                    Architecture, CI constraints, research, test plans
manifest/                Candidate pools, resolved profile, policy manifests
catalog/                 Approved Pickle/Quickstarts/bridge test catalog
harness/                 RimWorld test mod and Pickle feature files
src/                     Static checks, optimizer, planner, log normalization
tests/                   Parser, rule, solver, planner, report, algorithm tests
```

## Design principles

- Pin the RimWorld build and record exact mod versions/hashes used in each run.
- Preserve the submitted load order for the initial diagnostic run; report suggested changes separately.
- Keep Core, selected DLC, and required dependencies enabled in every trial.
- Distinguish a maximal set from a maximum set; report whether the optimizer proved optimal or only found a feasible result within its time budget.
- Treat content/assembly overlap and warnings as evidence, not automatic proof of incompatibility.
- Only learn a hard runtime incompatibility rule after the failing set has been minimized and reproduced.
- Keep test plans declarative and restricted to approved scenario IDs; AI proposes plans, deterministic code validates and executes them.
- Treat functional testing and performance benchmarking as separate phases.
- Never silently edit the user's source mod list. Produce a proposed profile and explain every change.
- Keep proprietary game files and authentication material out of public artifacts and logs.

## Next milestones

1. Add static content/assembly overlap inventory and improve unusual About.xml dependency edge cases.
2. Evaluate a maximum-weight solver against the greedy candidate-selection baseline.
3. Add normalized runtime evidence and Quickstarts/Pickle live-game validation.
4. Add evidence-driven human-approved experiment planning and bounded parallel matrix execution.

See:
- [Architecture](docs/architecture.md)
- [CI feasibility](docs/ci-feasibility.md)
- [Research notes](docs/research.md)
- [Validation scenario plan](docs/validation-plan.md)
- [Selection and orchestration](docs/selection-and-orchestration.md)


See also: [RimSort/RimPy parity and cycle handling](docs/rimsort-parity.md) and [bundled database provenance](databases/README.md).
