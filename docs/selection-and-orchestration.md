# Mod selection, compatibility discovery, and test orchestration

## Goal

Given a large pool of candidate mods, produce the largest useful profile that passes a defined validation policy. Explain which candidates were included or excluded, which dependencies were added, which combinations are known to fail, and how strong the evidence is.

Then generate a repeatable plan of tests and optional benchmarks, execute it against the real game, and feed verified results back into the compatibility model.

This is not just load-order sorting. It is a constrained optimization and experimental-testing problem.

## Existing tools and their roles

- **Pickle** remains the declarative integration-test runner and functional pass/fail oracle.
- **RimBridgeServer** supplies live inspection, structured control, operation/log journals, and optional Dubs Performance Analyzer integration.
- **GABS** manages game processes and exposes the live bridge to an AI client or external harness.
- **RimWorld Mod Manager** is the reference for dependency-aware diagnosis, load-order analysis, assembly/content overlap analysis, and bisection.
- **RimSort's CC0 Community Rules Database** is a source of versioned community load-order and incompatibility metadata.
- **NIST ACTS** is worth evaluating for constrained t-way covering-array generation. Covering arrays let a compact set of full-profile configurations cover many pairwise or higher-order factor combinations.
- **Google OR-Tools CP-SAT** is a strong candidate for the weighted selection problem and later test scheduling. It has a supported .NET package and handles Boolean constraints and optimization.

Do not immediately fork or vendor any of these projects. First exercise their released interfaces and decide what is missing.

## 1. Candidate selection as constrained optimization

### Terms that must not be confused

- A **maximal** working set cannot accept another candidate without breaking a constraint.
- A **maximum** working set has the greatest possible candidate count under the known constraints.
- A **maximum-weight** working set maximizes user preference or utility, which may prioritize some mods over raw count.

A simple greedy algorithm usually finds a maximal set, not necessarily a maximum set. The desired feature is a maximum or maximum-weight feasible set under the currently known model, followed by real-game validation.

Even an exact optimizer cannot prove compatibility when its constraints are incomplete. The result must therefore be described as the largest set supported by current evidence, not a mathematical proof that the mods can never conflict.

### Inputs

The selector should accept:

- Candidate mod IDs and their resolved content snapshots.
- Required mods and explicitly excluded mods.
- Core and selected DLC.
- Dependency requirements, including alternative dependencies where metadata supports them.
- Declared incompatibilities and version restrictions.
- Community load-order and incompatibility rules, including source revision.
- Existing runtime-validated incompatibility records.
- User preferences: equal priority, preferred candidates, pinned groups, or optional categories.
- A validation budget (maximum game launches, wall time, and/or runner cost).

Candidate IDs must be normalized by package ID, not display name. Workshop IDs and content hashes should be retained as source/version identity, but should not replace the package ID as the mod identity.

### Boolean model

For each candidate mod i, define a Boolean variable x_i:

- x_i = 1 when the mod is selected.
- x_i = 0 when the mod is not selected.

For a required dependency d of mod i:

x_i <= x_d

For an explicit incompatibility between i and j:

x_i + x_j <= 1

For a required mod:

x_i = 1

For an excluded mod:

x_i = 0

For a mod that requires at least one provider from a supported alternatives group A:

x_i <= sum(x_d for d in A)

The actual dependency model must be based on About.xml and RimWorld semantics supported by the selected game version. Do not assume every dependency is an ordinary mandatory package-ID edge.

The objective for an equal-priority request is:

maximize sum(x_i for i in candidate_mods)

Dependencies outside the candidate pool must still be enabled when required, but should not inflate the objective count unless the user explicitly placed them in the candidate pool.

For preferences, use weights:

maximize sum(weight_i * x_i)

The output should still show the raw count as well as the weighted score. Required items are hard constraints; preferences are soft priorities.

### Keep load ordering as a separate phase

Selection and ordering are related but not identical.

First find a feasible selected set. Then construct the partial-order graph from dependencies, loadAfter, loadBefore, version-specific rules, and community rules. Topologically sort it while preserving the submitted order wherever no rule requires a change.

If the graph contains a cycle, report the exact edges and their provenance. Do not silently discard a mod or pretend an arbitrary order is a valid fix. A policy may choose to suppress a weaker advisory edge, but that decision must be visible.

### Constraint provenance

Every selection constraint must record why it exists:

- game metadata;
- mod About.xml;
- community rules database and revision;
- manually pinned user decision;
- reproducible runtime test;
- inferred but unconfirmed evidence.

The optimizer should be able to explain: "Mod A was excluded because rule source X declares it incompatible with B", or "B was retained because A is mandatory and B is its dependency."

The system must distinguish hard constraints from soft evidence. A content overlap or warning should not automatically become a hard incompatibility.

## 2. Learn mod-to-mod incompatibilities

Static analysis discovers known conflicts; runtime testing discovers undocumented ones. Keep both in one evidence store, but label the evidence source and confidence.

### Static pair candidates

Before launching the game, generate candidate relationships from:

- explicit incompatibleWith metadata;
- community incompatibility rules;
- dependency and ordering contradictions;
- duplicate package IDs;
- duplicate assembly identities;
- overlapping Defs, XML patches, assets, or assembly ownership;
- log signatures and historical known-bad combinations.

An overlap means "investigate this pair", not "these mods are incompatible". Many mods deliberately overwrite or patch the same content and are designed to work in a particular order.

### Runtime pair test

To label a pair as a runtime incompatibility:

1. Establish a passing baseline profile.
2. Add mod A plus its full dependency closure; test.
3. Add mod B plus its full dependency closure; test.
4. Test A and B together with both dependency closures.
5. Keep the game build, mod hashes, settings, load order, seed, fixture, scenarios, and test policy fixed.
6. Repeat unstable results.
7. Minimize any failing set before recording a pair-specific rule.

A strong pairwise failure record means:
- baseline passes;
- A plus its requirements passes;
- B plus its requirements passes;
- A and B plus their requirements fail the same deterministic scenario;
- removing either member makes that scenario pass again.

This is much stronger than observing an error while A and B happen to be loaded in a large profile.

### Higher-order incompatibilities

Not every failure is pairwise. Three mods can fail together even if all three pairs pass independently. A mod can also conflict only in a specific load order, setting, save state, game version, or gameplay scenario.

Support a minimal failing set of size two or more. For a proven minimal failing subset S, record a no-good constraint:

sum(x_i for i in S) <= |S| - 1

This says that the exact entire set must not be enabled together. It does not claim that every pair in the set is incompatible.

Only add this learned constraint after the failure has been minimized and reproduced. Record the context: game build, content hashes, order, settings, scenario, fixture, seed, and log signature. A rule learned on one game version or mod revision should not automatically be treated as universal.

### Pairwise and t-way coverage

Testing every possible candidate subset requires 2^n configurations, which quickly becomes impractical.

Use a staged strategy:

- Start with static rules and dependency closure.
- Run a small deterministic smoke test on candidate subsets.
- Use constrained pairwise (2-way) covering arrays for broad interaction screening.
- Raise to 3-way or another strength for high-risk clusters, recently changed mods, or failure-prone areas.
- Use targeted pair tests and dependency-aware bisection to minimize failures found by the screening runs.

A covering array is not a proof that every runtime bug is detected. It is a way to cover all modeled t-way factor settings in a much smaller number of configurations. The factor model needs to encode dependencies and invalid combinations; otherwise the generated test matrix may contain impossible profiles.

NIST ACTS is worth evaluating before implementing our own covering-array generator. Its documentation explains t-way coverage and constrained combinations.

## 3. Construct a large working list

Use two phases.

### Phase A: exact static optimization

Run the optimizer with known hard constraints. Produce the highest-scoring feasible profile under that constraint model. If using OR-Tools CP-SAT, return the solver status (for example, optimal vs feasible/time-limited), objective value, selected package IDs, and a reason for every exclusion.

This phase is fast and deterministic. It does not require a RimWorld launch.

### Phase B: runtime verification and refinement

Run tests against the candidate solution. If it fails:

1. Identify whether the failure is a setup/infrastructure failure or a game/mod failure.
2. Verify the fixed base profile.
3. Use dependency-aware bisection to minimize the failure.
4. Run focused pair/cluster tests on the reduced suspect set.
5. Convert only reproduced minimal failures into learned incompatibility constraints.
6. Re-run the optimizer with those learned constraints.
7. Validate the new best-scoring profile.

Stop when the run budget is exhausted or the best-known candidate set passes the required test policy.

Store every tested configuration and result. The selector should be resumable: a workflow restart must not discard previous validated combinations.

### Greedy as a fast fallback

For a first prototype, a greedy incremental builder is simpler:

- begin with the mandatory base;
- consider candidates in user priority order;
- add the candidate plus its dependency closure;
- reject static constraint violations;
- run a small smoke test on the expanded set;
- retain the candidate when the test passes;
- otherwise record it as suspect and minimize the failure later.

This yields a **maximal** feasible set. It is a useful initial mode, but it should not be advertised as maximum-cardinality optimization. A later CP-SAT pass or local-improvement search can try swaps among excluded candidates.

## 4. AI/program-generated test plans

Do not let an AI invent arbitrary C# code or issue unrestricted live-game commands as its test plan. Give it a catalog of approved tests and a strict plan schema.

Each catalog entry should declare:

| Field | Purpose |
|---|---|
| id | Stable test identifier |
| runner | Pickle, Quickstarts, bridge script, or benchmark |
| purpose | Startup, UI, gameplay, compatibility, persistence, performance |
| gameVersions | Supported game builds |
| requiresMods / requiresDlc | Preconditions |
| fixture / seed | Deterministic starting state |
| scenario | Named Pickle feature or checked-in script |
| assertions | Explicit pass/fail checks |
| timeoutSeconds | Bounded execution |
| estimatedCost | Approximate runtime/runner cost |
| mutatesWorld | Whether a fresh fixture or game process is needed |
| benchmark | Whether this is a performance measurement |

The AI planner may select existing test IDs, parameters, and ordering. A normal program validates the plan against the catalog, enforces allowed operations and budgets, executes it, and decides pass/fail from deterministic assertions.

### Plan generation signals

The planner should use:

- selected and changed mods;
- dependency, incompatibility, and overlap findings;
- recent log signatures;
- prior failed scenarios;
- scenario coverage history;
- test prerequisites and estimated runtime;
- requested goal (quick smoke, broad validation, isolate a failure, or benchmark).

Examples of planner behavior:

- A changed mod with UI definitions selects the relevant menu/tab scenarios.
- A new candidate pair with prior overlap evidence selects a focused compatibility test.
- A failure during save/reload selects persistence scenarios and uses a known fixture.
- A request for a quick result selects static checks and the smallest smoke suite.
- A performance request adds a separate controlled benchmark phase.

The planner should return a RunPlan document containing the exact ordered test IDs, mod-profile hash, game build, fixtures, seeds, run limits, and benchmark settings. The plan is saved before execution so it can be reproduced.

### Suggested execution order

1. Static preflight (no game launch).
2. Resolve and hash mod content; create immutable staging snapshot.
3. Launch base profile; record startup and main-menu result.
4. Run Quickstarts world-generation/simulation smoke checks.
5. Run Pickle menu, UI, gameplay, and persistence scenarios.
6. Run targeted compatibility combinations when requested or triggered by evidence.
7. Run performance measurements separately, after functional correctness passes.
8. Consolidate artifacts and update the compatibility evidence database.

Each distinct mod configuration should be tested in a fresh game process. Changing ModsConfig.xml through a bridge does not mean the current in-memory session has loaded that different configuration. Record both configured mods and actually loaded mods; require a restart and readiness check before testing the new profile.

## 5. Performance and benchmarks (later phase)

RimBridgeServer exposes Dubs Performance Analyzer integration when DPA is installed and active. The bridge can check DPA availability, apply method/preset profiling, snapshot profiler rows, and reset/stop/clean up profiling.

This is useful, but keep benchmark execution separate from compatibility gates:

- fixed game build, profile, save, seed, and scenario;
- dedicated warm-up phase;
- reset profiler state between trials;
- repeat the same action sequence;
- record average, max, total, call count, and per-call metrics when available;
- compare against a baseline captured on the same runner class;
- retain raw snapshots and environment details.

Performance measurements are noisy. Avoid failing ordinary PRs on a tiny timing difference until the benchmark has a stable baseline and a measured tolerance. Start with scheduled or manually dispatched benchmarks.

## 6. Recommended libraries and project boundaries

### OR-Tools CP-SAT

Evaluate the official .NET NuGet package for:
- maximum-cardinality and weighted feasible mod selection;
- user-priority constraints;
- selecting test configurations under a launch budget;
- scheduling test suites with prerequisites and resource limits.

Keep the solver behind a small interface so the manifest and evidence model do not depend on it. It is a solver, not a RimWorld compatibility database.

### NIST ACTS

Evaluate it for constrained t-way test generation. It addresses the combinatorial explosion of candidate combinations; it does not execute RimWorld or decide whether a mod works.

### RimBridgeServer SDK

Use the existing server as a runtime dependency. If an essential capability is missing, add a small companion DLL that references the published SDK. Do not copy the full server implementation unless a concrete integration blocker justifies a maintained fork.

### Pickle

Keep scenarios in checked-in Gherkin features. Use the bridge for external inspection, adaptive diagnostics, and profiling; keep Pickle as the deterministic functional test runner.

## 7. Minimum implementation plan

1. Add a normalized candidate manifest with required, excluded, and preferred mod lists.
2. Implement dependency closure, static incompatibility rules, and an explanation report.
3. Add an initial greedy builder and test it with synthetic dependency/conflict graphs.
4. Evaluate OR-Tools CP-SAT against the same fixtures; compare result quality and solver time.
5. Add runtime test result storage keyed by game/mod/scenario hashes.
6. Add deterministic pair testing and minimal-failing-set recording.
7. Evaluate NIST ACTS for constrained 2-way and 3-way matrices.
8. Add a checked-in scenario catalog and validated RunPlan schema.
9. Add a planner that selects approved scenarios from evidence and a user goal.
10. Add RimBridgeServer/GABS control and DPA benchmarking as optional integrations.

The first deliverable should be an explainable optimizer over metadata rules, not a self-modifying AI. Once its selection decisions can be tested thoroughly, runtime evidence can safely refine its constraints.


## Implemented relationship semantics

The first resolver exposes four distinct rule types:

- **Hard incompatibility:** an explicit policy constraint; both members are not selected together. A source and rationale are mandatory.
- **Alternative group:** at most one option is selected by preference/priority. This does not state that alternatives crash together.
- **Override:** both mods remain selected; the overridden mod is ordered before the mod that replaces or patches it.
- **Overlap:** both mods remain selected and a diagnostic finding is emitted. No incompatibility or ordering edge is inferred.

This deliberately prevents shared Defs, assemblies, XML patch targets, or similar functionality from being promoted automatically into a hard exclusion. The executable behavior and JSON manifest are specified in [implementation details](implementation.md). The current priority-ordered greedy selection is deterministic, but is not a proof of maximum cardinality or maximum weight; the exact solver remains a later milestone.
