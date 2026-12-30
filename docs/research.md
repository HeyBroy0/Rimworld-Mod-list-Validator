# Related projects and reuse recommendations

Research reviewed on 2026-12-29. These projects materially overlap with the proposed validator, so the design should integrate with them and avoid rebuilding their core capabilities.

## 1. RimWorks/Pickle — primary integration-test engine

Repository: https://github.com/RimWorks/Rimworld-Pickle  
License: MIT  
Documented game versions: 1.5, 1.6, and 1.7.

Pickle is the closest match to the central requirement. It runs Gherkin scenarios against a live RimWorld session, drives supported real UI widgets, waits for real simulation state, and records failures. Its documentation describes:
- unattended mode via `-pickle-run`;
- deterministic seeds and scenario/run timeouts;
- main-menu checks, button/widget clicks, main tabs, dialogs, selection, and key input;
- checks for logged errors and warnings;
- movement orders and simulation checks;
- construction-designator and blueprint checks;
- save/reload assertions;
- HTML reports, JUnit XML, Cucumber messages, JSON summaries, log tails, and failure screenshots.

**Recommendation:** use Pickle as the live scenario runner. Keep validator-specific Gherkin features in a small harness mod. Avoid writing a second UI automation engine.

Useful references:
- https://github.com/RimWorks/Rimworld-Pickle/blob/main/README.md
- https://github.com/RimWorks/Rimworld-Pickle/blob/main/Docs/steps.md
- https://github.com/RimWorks/Rimworld-Pickle/blob/main/Docs/autorun.md
- https://github.com/RimWorks/Rimworld-Pickle/blob/main/Docs/reports.md

## 2. RimWorks/Quickstarts — primary smoke-test harness

Repository: https://github.com/RimWorks/Rimworld-Quickstarts  
License: MIT.

Quickstarts skips the normal menu flow and starts a deterministic, preconfigured colony. A quickstart can run a verification method after map generation and a chosen number of simulation ticks. The command-line mode can emit JSON and JUnit, include the random seed, report the stage where a timeout occurred, and fail on unexpected game log errors. It also distinguishes errors logged before the verification phase begins.

**Recommendation:** run Quickstarts before Pickle. It is a fast way to detect startup, world-generation, map-generation, and early simulation problems. It complements Pickle; it does not replace main-menu or menu-navigation tests.

Useful reference: https://github.com/RimWorks/Rimworld-Quickstarts

## 3. RimWorks/mod-ci — primary GitHub Actions integration

Repository: https://github.com/RimWorks/mod-ci

This repository contains reusable GitHub workflows and actions for building RimWorld game images from Steam and running Pickle suites in a game container. The `pickle-suite` workflow builds/stages a test mod, supports additional staged or Workshop mods, runs the live game, and publishes report artifacts/job summaries. The `game-image` workflow builds version-specific images and avoids repeated Steam downloads when the build ID is unchanged.

**Recommendation:** consume the reusable workflows for the first online prototype. Only replace them if the validator needs a capability they do not expose.

Useful references:
- https://github.com/RimWorks/mod-ci/blob/main/docs/workflows.md
- https://github.com/RimWorks/mod-ci/blob/main/docs/actions.md

## 4. RimWorld Mod Manager — primary reference for static checks, log analysis, and isolation

Repository: https://github.com/Kansikoru/rimworld-mod-manager  
License: MIT (as stated by the project README).

Its architecture describes distinct modules for:
- parsing mod folders and `About.xml`;
- dependency checks and load-order sorting;
- assembly-level dependency inspection;
- detecting content/Def overrides;
- reading game logs and identifying probable crash causes;
- tracking load time and per-mod profiles;
- finding broken mods through dependency-aware bisection.

The `src/bisect.rs` implementation is especially relevant. It keeps a fixed base, includes transitive requirements when constructing each test set, preserves load order, and handles cases where neither half fails alone but a combination of mods fails together. That is a better reference than a naive "turn off half the list" script.

**Recommendation:** use this project as the design reference for static diagnostics and the bisection state machine. Implement a small, testable validator-specific analyzer rather than embedding the desktop application's full UI and Steam management stack.

Useful references:
- https://github.com/Kansikoru/rimworld-mod-manager/blob/main/ARCHITECTURE.md
- https://github.com/Kansikoru/rimworld-mod-manager/blob/main/src/analyzer.rs
- https://github.com/Kansikoru/rimworld-mod-manager/blob/main/src/bisect.rs

## 5. RimSort and its Community Rules Database — ordering knowledge

Repositories:
- https://github.com/RimSort/RimSort
- https://github.com/RimSort/Community-Rules-Database

RimSort is a cross-platform mod manager with load-order sorting and diagnostics for missing dependencies, incompatibilities, and ordering problems. Its Community Rules Database is a separate data repository containing package-ID keyed load-after/load-before/incompatibility relationships.

The database is licensed CC0 1.0 Universal, which makes it a useful source of reusable ordering metadata. The RimSort application itself is GPL-3.0; if we ever reuse application code rather than its data, review the license implications before doing so.

**Recommendation:** consume the CC0 community rules data as an external, versioned input. Keep our parser and report model independent of the RimSort application.

## 6. RimTest Redux — complementary unit-test layer

Repository: https://github.com/ilyvion/rimtest-redux  
License: dual MIT / Apache-2.0.

RimTest Redux is an in-game unit-test framework for mod authors. It discovers attributed test suites and reports pass/fail/skip details in a test-runner window. It is useful for tests that belong to a mod's own C# implementation, but it is not a replacement for whole-profile startup and gameplay testing.

**Recommendation:** support it as an optional test source later. Do not require every mod in a profile to ship RimTest tests.

## Suggested composition

| Concern | Recommended building block |
|---|---|
| Mod metadata and load-order rules | Own small parser + RimSort CC0 rules |
| Startup/world-generation smoke | Quickstarts |
| Main-menu and gameplay interactions | Pickle |
| CI game install/container/run | RimWorks/mod-ci |
| Log analysis and likely culprit mapping | Own normalized report, informed by RimWorld Mod Manager |
| Broken-mod isolation | Dependency-aware bisection inspired by RimWorld Mod Manager |
| Mod-author unit tests | Optional RimTest Redux integration |

The differentiator should be the **orchestrator for arbitrary mod profiles**: taking an existing profile, resolving a reproducible snapshot, coordinating multiple test layers, and automatically isolating failures. The underlying game-test and ordering capabilities already exist elsewhere.
