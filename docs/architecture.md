# Architecture

## Objective

Given a reproducible RimWorld mod profile, answer four separate questions:

1. Does the game build reach a usable main menu?
2. Does a deterministic test world load and continue simulating?
3. Do selected ordinary UI and gameplay workflows complete without new fatal errors?
4. When something fails, what evidence points to a specific mod or a set of interacting mods?

The validator should report evidence and confidence. It should not claim that a mod is the cause merely because its name appears somewhere in a stack trace.

## System overview

```text
Mod profile + game version + test policy
                 |
                 v
        1. Manifest normalizer
                 |
                 v
        2. Static preflight
           |         |
           |         +--> dependency / order graph
           |         +--> community rules
           |         +--> DLL and content inventory
           v
        3. Immutable staging area
           |
           v
        4. Live game runner (Linux container + display)
           |
           +--> Quickstarts smoke verification
           |
           +--> Pickle UI and gameplay scenarios
           |
           v
        5. Evidence collector
           |    - Player.log / engine log
           |    - Quickstarts JSON + JUnit
           |    - Pickle HTML + JUnit + screenshots
           |    - effective ModsConfig.xml
           |    - game/mod build identifiers
           v
        6. Log and conflict analyzer
           |
           +--> normalized errors and warnings
           +--> suspected mod attribution
           +--> static conflict context
           |
           v
        7. Optional dependency-aware bisection
           |
           v
        8. Consolidated report + downloadable artifacts
```

Keep the static checker, orchestration code, game harness, and report model separate. That lets the metadata and log parsers run on every pull request without downloading or launching the game.

## Input contract

The long-term input should be a normalized manifest that can be generated from an existing `ModsConfig.xml`. The validator must not require users to hand-maintain two competing lists.

A proposed manifest shape:

```json
{
  "schemaVersion": 1,
  "game": {
    "version": "1.6",
    "steamBranch": "version-1.6.x",
    "buildId": null
  },
  "profile": {
    "name": "baseline",
    "mods": [
      {
        "packageId": "example.framework",
        "source": "workshop",
        "publishedFileId": "1234567890",
        "contentSha256": null,
        "enabled": true
      }
    ]
  },
  "testPolicy": {
    "scenarioSet": "baseline",
    "seed": "validator-baseline-001",
    "warningBudget": 0
  }
}
```

This is a design example, not a committed schema. The final format must also preserve the exact active load order, DLC selection, local mods, and any game-specific metadata required by the selected RimWorld version.

A run is reproducible only when it records:
- RimWorld version, Steam branch, and resolved build ID.
- The effective `ModsConfig.xml` and its hash.
- Every enabled mod's package ID, source identifier, content hash, and observed version.
- Load order, enabled DLCs, test harness version, scenario set, and random seed.
- Runner image digest and run timestamps.

Workshop subscriptions can update independently of a validator run. Resolve content once, hash it, and use that staged snapshot for the main run and every isolation trial.

## Static preflight

The first executable should be a small cross-platform CLI. It should read the profile and mod directories without starting the game.

Checks, in order:

1. **Profile integrity:** malformed `ModsConfig.xml`, duplicate package IDs, missing mod directories, invalid or unknown package IDs, and missing Core/DLC entries.
2. **Game-version support:** compare each mod's declared supported versions with the selected game version. Report unknown metadata separately from a confirmed mismatch.
3. **Declared dependencies:** resolve required package IDs, identify disabled/missing dependencies, and calculate transitive dependency closure.
4. **Load order:** compile `loadAfter`, `loadBefore`, dependency, and community-rule edges; detect violated constraints and cycles while retaining the submitted order.
5. **Declared incompatibilities:** evaluate `incompatibleWith` declarations and community rules against enabled mods.
6. **Content inventory:** list assemblies and relevant files; report duplicate assembly identities and overlapping replacements as evidence, not automatic proof of a runtime conflict.
7. **Suggested repair:** generate a separate candidate order/profile. Never overwrite the submitted profile.

Use the CC0 [RimSort Community Rules Database](https://github.com/RimSort/Community-Rules-Database) as an optional rules input. Record the database revision in each report so a new rule-set cannot silently change the result of an old run.

The static report should distinguish:
- confirmed errors (for example, a required dependency is absent);
- declared conflicts (the metadata explicitly says two enabled mods are incompatible);
- order violations (a known ordering constraint is not satisfied);
- potential overlaps (two mods affect the same file/assembly/Def and need runtime verification);
- informational observations (version metadata absent, duplicate shared library, etc.).

## Runtime validation

Use two complementary in-game harnesses rather than creating a new game automation framework.

### Quickstarts: fast deterministic smoke verification

[Quickstarts](https://github.com/RimWorks/Rimworld-Quickstarts) supplies a repeatable test world and a command-line verification mode. It can:
- start a known test scenario with a fixed seed;
- verify the world and map after generation;
- advance a configured number of ticks before assertions;
- fail on unexpected game log errors, with a configurable warning/error allowance;
- write JSON and JUnit XML;
- report failures that happened before the quickstart itself began.

Use this as the first live-game gate. It is fast and provides clear stage information, but it intentionally bypasses normal menu navigation.

### Pickle: menu, UI, and gameplay integration

[Pickle](https://github.com/RimWorks/Rimworld-Pickle) runs Gherkin scenarios inside a live RimWorld process. Its built-in steps cover:
- checking that the main menu is open;
- clicking vanilla buttons and tagged widgets;
- opening main tabs and dialogs;
- selecting in-game objects;
- checking that mods and definitions loaded;
- issuing pawn movement orders and checking the resulting state;
- using the real construction designator and asserting that a blueprint was placed;
- advancing simulation ticks and checking that the engine remains active;
- save/reload checks;
- checking newly logged errors and warnings.

This closely matches the intended validator. Add a small validator harness mod that owns generic baseline scenarios, then allow profile-specific scenario sets to be configured later.

Pickle's UI driver dispatches events to supported game widgets; it is not a general-purpose computer-vision agent. Some custom controls that manually inspect input events may not be automatable through its widget steps. Such cases should be reported as unsupported/manual rather than passed.

## Diagnostics model

Every finding should be a normalized record with fields similar to:

```json
{
  "id": "stable-signature",
  "phase": "gameplay",
  "severity": "error",
  "category": "runtime-exception",
  "message": "normalized message",
  "occurrences": 3,
  "firstSeen": "00:01:42",
  "stackTrace": [],
  "candidateMods": [
    { "packageId": "example.mod", "confidence": "medium", "reason": "first mod-owned frame" }
  ],
  "scenario": "construction-blueprint",
  "allowlisted": false
}
```

The parser must support the log formats emitted by the selected RimWorld versions. Current tooling already distinguishes the legacy Unity/Mono log format from the newer engine format, so do not assume one regex set will remain correct across all versions.

Initial categories:
- infrastructure failure (Steam, download, container, display, timeout);
- game startup or loading failure;
- XML/Def/reference loading error;
- missing method/type/field or assembly resolution failure;
- patch application failure;
- runtime exception during a scenario;
- save/load serialization failure;
- warning or informational message;
- test assertion failure.

For each error, normalize volatile values such as timestamps, line numbers, and generated IDs before grouping duplicates. Preserve the original text and full stack trace in the raw evidence. Attribute a mod only when the path, assembly, namespace, or stack frame is specific enough; shared libraries and ambiguous frames must remain unassigned.

Warnings should be visible but should not all fail the run. Maintain a versioned allowlist with a reason, matcher, and expiry/review date. Even allowlisted messages remain in the report.

## Conflict model

A conflict has different meanings at different layers:

| Type | Evidence | Confidence |
|---|---|---|
| Declared incompatibility | `About.xml` or community rule | High that it is declared; not proof of a crash |
| Load-order violation | Explicit ordering edge is reversed | High |
| Content overlap | Multiple mods replace or define the same content | Potential conflict only |
| Assembly overlap | Same assembly identity appears in multiple mod folders | Potential conflict; shared libraries may be intentional |
| Patch/runtime conflict | A reproducible error or failed assertion with relevant patch/stack evidence | Medium to high, depending on attribution |
| Gameplay regression | A deterministic scenario fails with a known-good baseline passing | High that the profile breaks this scenario; mod attribution still requires isolation |

Do not equate "two mods touch the same Def" with "the combination is broken". Load order may make the overlap intentional.

## Automated isolation

Only start bisection after the full profile fails and a minimal base profile passes the same test.

The isolation engine should:
1. Keep Core, selected DLC, the validator harness, and explicitly required frameworks in the fixed base.
2. Build a transitive dependency closure for every candidate subset.
3. Preserve the original relative load order in every trial.
4. Run the same game build, staged mod hashes, save fixture, scenario set, and seed for every trial.
5. Split candidates into dependency-closed groups and ask the same pass/fail oracle each time.
6. Handle interaction-only failures: if neither half fails alone but the combination does, keep one group enabled while reducing the other, then reverse the search.
7. Repeat a borderline result to detect flakiness before naming a culprit.

This is more robust than repeatedly removing arbitrary halves. [RimWorld Mod Manager's bisection implementation](https://github.com/Kansikoru/rimworld-mod-manager/blob/main/src/bisect.rs) already documents dependency closures and multi-mod interaction handling; use it as the algorithmic reference.

The final result may be:
- one likely culprit;
- a minimal set of mods that fail only together;
- a dependency/ordering problem rather than a faulty mod;
- failure already present in the fixed base;
- inconclusive due to nondeterminism or infrastructure.

Bisection must be opt-in initially. It can launch the game many times and should never mutate the user's original profile.

## Reports and artifacts

A completed run should produce:
- `report.json`: stable machine-readable summary and findings;
- `report.md`: concise human summary for the Actions job summary or pull request;
- `junit.xml`: scenario results for CI test reporting;
- `report.html`: Pickle's browsable report where available;
- `logs/`: raw game logs and normalized excerpts;
- `screenshots/`: failed-scenario evidence;
- `manifest.resolved.json`: exact resolved profile and hashes;
- `trials.jsonl`: every bisection subset, result, seed, and duration.

A failed game run must still upload its logs and partial reports. Use `if: always()` on artifact upload and report publication steps.


## External live-game bridge

[Pickle](https://github.com/RimWorks/Rimworld-Pickle) remains the declarative scenario runner and functional pass/fail oracle. [RimBridgeServer](https://github.com/pardeike/RimBridgeServer) is an optional live inspection/control plane: it can report game/UI state, inspect the configured and loaded mod sets, expose operation/log journals, run structured scripts, and collect optional Dubs Performance Analyzer snapshots. [GABS](https://github.com/pardeike/GABS) can supervise the process and expose the bridge to external AI/harness clients.

Use the bridge for state discovery, adaptive diagnosis, and optional profiling. Keep baseline test assertions in checked-in Pickle/Quickstarts scenarios so test results are deterministic and reviewable. The bridge can change the on-disk mod configuration, but a changed configuration must be loaded by a fresh game process before it is treated as the active session.

## Candidate selection and test planning

The candidate-pool optimizer, compatibility evidence model, constrained pairwise/higher-order test generation, and AI-generated RunPlan are specified separately in [selection and orchestration](selection-and-orchestration.md). The key separation is that an optimizer selects against known constraints, while the game test harness supplies new evidence. Do not promote inferred overlaps or unminimized failures into hard incompatibility constraints.


## First executable milestone

The current static implementation is a Python 3.11+ CLI that imports ModsConfig.xml without modifying it and resolves a curated candidate manifest. Its relationship model keeps four concepts separate: hardIncompatible (explicit selection exclusion), alternativeGroups (choose one preferred implementation, without claiming a crash), overrides (retain both and order the overrider after the overridden mod), and overlaps (informational only). See [implementation details](implementation.md).
