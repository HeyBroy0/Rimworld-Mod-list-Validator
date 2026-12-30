# Validation scenario plan

This is the initial baseline test matrix. The first suite should be short, deterministic, and focused on common loading/UI/simulation failures. Broader scenarios can be added after the baseline has stable pass/fail behavior.

## Scenario matrix

| Phase | Scenario | Core assertions | Harness |
|---|---|---|---|
| Startup | Process starts and reaches main menu | Main menu is present; required mods are reported loaded; no fatal startup/definition errors | Pickle + log collector |
| Main menu | Open and close a standard menu/dialog | Expected page/window opens; close returns to a usable menu | Pickle |
| In-game UI | Load test fixture and open main tabs | Tabs exist and draw; dialogs can open and close; no new errors | Pickle |
| World generation | Generate a fixed test world/map | Generation completes with the recorded seed; expected map state exists | Quickstarts |
| Simulation | Advance a fixed number of ticks | Game remains alive; simulation advances; no unexpected errors | Quickstarts + Pickle |
| World event | Trigger a deterministic non-combat world/story event | Event state changes as expected; no new errors | Quickstarts or Pickle |
| Pawn order | Issue an ordinary movement/work order | Order is accepted and the expected state is reached before timeout | Pickle |
| Construction | Use the actual construction designator | Blueprint appears at the expected cell; optional follow-on asserts completion | Pickle |
| Persistence | Save and reload the test world | Save round-trip completes and no new serialization errors appear | Pickle |
| Final health | Return to a safe menu state and exit | Process exits normally; final log tail is retained | Runner + log collector |

## Test isolation rules

- Start each scenario from a known fixture or known quickstart state.
- Prefer one scenario per fresh world when state mutation could affect later cases.
- Pin a fixed seed and record it in every report.
- Use stable def names or translation keys, not localized button captions, wherever Pickle supports them.
- Give every scenario a timeout. A hung menu or command must fail with a useful timeout reason rather than stall the whole workflow.
- Verify that the intended UI action actually happened. A click step completing is not sufficient if the page/window state did not change.
- Record error-count deltas around each scenario, so a startup error is not misattributed to a later action.
- Preserve the full game log even when a scenario fails early.

## Severity and gating

Initial gate policy:

| Finding | Default effect |
|---|---|
| Game process fails before main menu | Fail |
| Missing required dependency or explicit incompatibility | Fail preflight |
| Invalid load-order constraint | Fail preflight or mark blocked when the rule is advisory |
| Fatal crash / unhandled exception during a scenario | Fail |
| Scenario assertion fails | Fail |
| Infrastructure/download/display failure | Infrastructure failure; do not label a mod broken |
| Warning without a known harmful effect | Report; do not fail by default |
| Known noisy warning | Report as allowlisted; do not hide it |
| Potential content overlap without a runtime failure | Informational finding |

The warning allowlist must be reviewed and versioned. Never add a broad rule such as "ignore all warnings from this mod".

## Suggested starter feature set

The first Pickle feature set should contain:
- a main-menu reachability scenario;
- a main-menu button/dialog navigation scenario;
- an in-game tab navigation scenario;
- a test-fixture load scenario;
- a normal pawn movement or work-order scenario;
- a construction blueprint placement scenario;
- a save/reload scenario;
- a check for unexpected errors during each scenario.

Keep the Quickstarts smoke test separate. Its purpose is rapid deterministic world generation and simulation verification, not menu coverage.

## Expansion after the baseline

Once the first test set is stable, add:
- several named fixtures representing different gameplay states;
- one or more non-combat world-event cases;
- optional DLC-specific scenarios gated by whether that DLC is enabled;
- mod-specific feature packs selected by package ID;
- longer simulation tests and load-time/tick-cost trend collection;
- matrix runs for a small, intentionally selected set of mod combinations.

Do not immediately run every possible pair of mods. Pairwise testing grows quickly and can be misleading when dependencies or shared frameworks are involved.

## Bisection acceptance criteria

Automatic isolation should not ship until all of these are true:

1. A clean base profile passes the same scenario that the full profile fails.
2. Each trial uses the same game build, mod content hashes, seed, scenario version, and load-order rules.
3. The candidate set always includes the transitive requirements of enabled mods.
4. The relative order of enabled mods is unchanged from the original profile.
5. The algorithm detects interaction-only failures, not only single-mod failures.
6. Flaky results are repeated and marked inconclusive when they are not stable.
7. The report shows every tested subset, result, duration, and the reason a mod was kept or excluded.
8. The process never edits the user's submitted profile in place.

The first isolation release should suggest a minimal failing set. Automatically changing the profile or modifying mod source is out of scope until the diagnostic accuracy is measured.
