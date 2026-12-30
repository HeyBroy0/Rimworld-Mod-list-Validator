# Parallel profile validation

## Scope

The first parallel runner is a deterministic **synthetic fixture harness**. It exercises the real
ModsConfig.xml importer, About.xml metadata scanner, dependency checks, load-order rules, and
cycle diagnostics. It does not download Workshop content, launch RimWorld, or claim that a
synthetic startup outcome is a live-game result.

Seven independent matrix jobs run concurrently, with one fixture profile and one artifact per
job. Each job has its own runner workspace and report directory.

## Seven interaction-focused profiles

| Fixture | Interaction coverage |
|---|---|
| framework-chain | Framework/provider/dependent chains and inferred prerequisite ordering |
| ui-overlays | UI extension dependencies, load-before/load-after constraints, and a removable leaf patch |
| storage-logistics | Shared API providers, downstream consumers, and declared-incompatibility warnings |
| ecology-world | World-generation layers, overlay dependencies, ordering cycles, and ambiguous error evidence |
| research-production | Alternative dependencies and an intentionally missing provider |
| narrative-events | Event and dialogue extensions with a two-stage simulated recovery |
| integrated-systems | Cross-subsystem dependency graph, community ordering cycle, and a recovery candidate |

All fixture.* package IDs and About.xml records are synthetic. The profile definitions are
chosen to exercise structural interactions, not to represent or rank real Workshop mods.

## Retry policy

The harness only considers an exact package ID cited by structured diagnostic evidence. It will
remove a candidate only when exactly one cited package is active, not protected, and not required
by another active package. Core, DLC-like ludeon.* IDs, and fixture entries marked protected
are never removed. Ambiguous evidence and required providers produce needs_human_review.

Each retry writes a separate ModsConfig.xml, static analysis report, profile hash, and retry-history
entry. The original ModsConfig.xml remains unchanged. Up to five retry attempts are permitted by
the runner; the GitHub matrix profiles exercise zero, one, and two retry scenarios.

A retry that reaches the simulated success state is recorded as recovered_failure, not a clean
pass. This keeps clean validation separate from a profile that needed an exclusion.

## Running locally

~~~bash
python -m pip install --no-deps -e .
python -m unittest discover -s tests -v
python scripts/run_validation_pack.py --pack-id integrated-systems --output-dir reports/integrated-systems
~~~

The GitHub Actions workflow runs all seven matrix entries with fail-fast disabled and
max-parallel set to seven. Each job uploads report.json, static analysis output, retry history,
content hashes, and the exact final profile used by the simulation.
