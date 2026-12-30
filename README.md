# RimWorld Mod List Validator

A CI-driven validator for RimWorld mod lists. The goal is to determine whether a selected mod profile can load and survive a repeatable set of normal gameplay checks, then produce evidence that helps identify the mod or interaction responsible for failures.

> **Project status:** design scaffold. No validator executable or live-game workflow has been implemented yet.

## Design direction

Build this as a layered validator rather than a single launch-and-grep script:

1. **Static preflight** — read `ModsConfig.xml` and each mod's `About.xml`; check duplicate package IDs, missing dependencies, supported game versions, load-order rules, declared incompatibilities, and obvious assembly/file overlaps.
2. **Startup smoke test** — start the selected RimWorld build with a deterministic quickstart and capture startup/def-loading diagnostics.
3. **Live gameplay scenarios** — use [RimWorks/Pickle](https://github.com/RimWorks/Rimworld-Pickle) to exercise the real game UI and simulation: main menu, in-game tabs and dialogs, world/map generation, safe world events, pawn orders, construction blueprints, and save/reload.
4. **Log and conflict analysis** — classify errors and warnings, retain the raw logs, associate stack traces and overlapping assets with candidate mods, and distinguish hard failures from known noise.
5. **Automated isolation** — when a full profile fails but its base profile passes, run dependency-aware delta debugging to find a single suspect or a group of mods that only fail together.

## Why GitHub Actions is viable

The [RimWorks/mod-ci](https://github.com/RimWorks/mod-ci) project already provides reusable workflows for building a RimWorld game image and running Pickle against a live game in a container. This gives us a practical online-first path on GitHub-hosted Linux runners. See [CI feasibility](docs/ci-feasibility.md) for the credential, platform, and reproducibility constraints.

## Existing projects to build on

- [Pickle](https://github.com/RimWorks/Rimworld-Pickle) — live-game Gherkin scenarios, UI interactions, simulation assertions, screenshots, JUnit and HTML reports.
- [Quickstarts](https://github.com/RimWorks/Rimworld-Quickstarts) — deterministic quicktest worlds with JSON/JUnit verification and startup log checks.
- [RimSort Community Rules Database](https://github.com/RimSort/Community-Rules-Database) — community load-order rules, released under CC0.
- [RimWorld Mod Manager](https://github.com/Kansikoru/rimworld-mod-manager) — dependency/load-order checks, log analysis, override diagnostics, and dependency-aware broken-mod search.
- [RimTest Redux](https://github.com/ilyvion/rimtest-redux) — in-game unit tests for mod authors; complementary to whole-list integration tests.

The comparison and recommended division of responsibility are in [research notes](docs/research.md).

## Proposed repository layout

```text
.github/workflows/       GitHub Actions entry points
docs/                    Architecture, CI constraints, research, scenario plan
manifest/                Example mod-list and test-profile manifests
harness/                 RimWorld test mod and Pickle feature files
src/                     Static checks, log normalization, bisection controller
tests/                   Parser, rule, report, and algorithm tests
```

## Design principles

- Pin the RimWorld build and record the exact mod versions/hashes used in each run.
- Preserve the submitted load order for the first run; report suggested changes separately.
- Keep Core, DLC, and required dependencies enabled during isolation runs.
- Treat warnings as evidence, not automatic failures. Use a reviewed allowlist and retain ignored messages in the report.
- Keep each scenario reproducible with a seed, fixture, game build ID, profile hash, and scenario version.
- Never silently edit the user's source mod list. Produce a proposed corrected profile and explain every change.
- Keep proprietary game files and authentication material out of public artifacts and logs.

## First milestone

Implement the static manifest/metadata validator and its unit tests. In parallel, add a minimal Quickstarts smoke-test profile and a Pickle suite for main-menu, menu/tab, movement-order, construction-blueprint, and save/reload checks. Only after those produce stable artifacts should automatic bisection be enabled.

See:
- [Architecture](docs/architecture.md)
- [CI feasibility](docs/ci-feasibility.md)
- [Research notes](docs/research.md)
- [Validation scenario plan](docs/validation-plan.md)
