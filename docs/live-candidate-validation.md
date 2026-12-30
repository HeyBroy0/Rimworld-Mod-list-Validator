# Live candidate-pack validation

## What this campaign does

The live campaign tests seven real candidate profiles against one pinned RimWorld 1.6 game image. One image is built or reused, then seven independent GitHub Actions jobs run the same checked-in Pickle feature suite. The jobs are concurrent, fail independently, and each uploads its own report and input-provenance artifact.

This is separate from the seven synthetic fixture jobs in parallel-validation.yml. The synthetic jobs test the Python XML and metadata analyzer; the live campaign launches RimWorld and checks the actual staged Workshop packages.

## Candidate packs

| ID | Candidate set | Interaction question |
|---|---|---|
| baseline | No additional Workshop mods | Does the game, Pickle, harness, and CI setup pass without optional candidates? |
| ui-tools | Dubs Mint Menus + Work Tab (Continued) | Do the UI extensions coexist during menu, research-tab, and colony workflows? |
| worldgen | Geological Landforms + Map Preview + HugsLib | Do the world-generation/map-preview mods and their declared library dependency load together? |
| plant-food | Vanilla Expanded Framework + Vanilla Plants Expanded + Vanilla Cooking Expanded | Do the shared framework and two dependent content mods coexist? |
| ui-production | UI tools + plant/food stack | Does the UI group coexist with the framework and content group? |
| world-production | Worldgen group + plant/food stack | Do the world/map and framework/content groups coexist? |
| integrated | Every candidate above | Does the full combined set expose a higher-order conflict? |

The Workshop published-file IDs are pinned in validation/rimworld-1.6-live-modpacks.json. The manifest records package IDs and declared dependency edges. The preparation script rejects duplicate package IDs, missing declared providers, and a provider staged after its dependent.

Harmony, RimLogging, Pickle, Core, and the validator harness are added by the shared CI staging process. HugsLib is included explicitly because Map Preview declares it as a dependency. Vanilla Plants Expanded and Vanilla Cooking Expanded are staged after their shared Vanilla Expanded Framework provider.

## Live scenarios

Every pack runs the same harness features:

- Startup: reaches the main menu and checks startup error logs.
- UI navigation: opens the new-colony scenario page and the colony research tab.
- Colony simulation: advances the simulation, places a stockpile zone, and uses the actual build designator to place a blueprint.
- Persistence: changes a pawn skill, saves and reloads, and verifies the value persisted.
- World view: opens the world view, moves its camera to a known tile, and closes it cleanly.
- Candidate-specific assertions: confirms every implicit and selected package is actually loaded, then checks each declared dependency loads before its dependent.

The harness deliberately does not run Pickle's entire upstream feature collection: the upstream collection contains scenarios outside this validator's selected smoke-test scope. It also does not yet run a fresh-seed world-generation campaign through Quickstarts. World-view navigation is covered, but it is not equivalent to deterministic new-world generation. That remains a follow-up integration.

## Static checks and evidence

After Pickle runs, the workflow runs the existing RimWorld Mod List Validator against the generated ModsConfig.xml and the staged/Workshop mod roots. Error-level static findings fail the job; warnings and rejected ordering edges are retained in static-analysis.json for review.

Each job uploads:
- Pickle summary, HTML, JUnit, log, and any screenshots emitted by the live runner;
- static-analysis.json when staging produced a profile;
- input-provenance.json, including each candidate package ID, Workshop item ID, About.xml package-ID verification, and per-file SHA-256 hashes;
- diagnostic text explaining why a stage did not run.

The provenance step verifies that each candidate Workshop folder and the shared RimLogging folder's About.xml matches the manifest package ID. It does not assume that a pinned published-file ID implies immutable content; the actual files are hashed for the run.

The workflow does not remove mods automatically. A failed pack is diagnostic evidence, not proof that one named package is individually defective. Minimize and reproduce a failure before creating a persistent incompatibility rule or suggesting an exclusion.

## Running it

The pull request workflow runs this campaign for changes to the manifest, harness, scripts, tests, and workflow. It can also be started manually from the GitHub Actions tab using the workflow-dispatch trigger.

The game image is built through RimWorks/mod-ci v5 for Steam branch public, with game version 1.6 written into ModsConfig.xml. The image is pushed to the private GHCR package ghcr.io/heybroy0/rimworld-validator-game. That image is reused by all seven pack jobs. The shared game-image workflow serializes Steam login builds; the seven test legs then run concurrently.

The first private game image must be built from a Steam account that owns RimWorld. The upstream image action checks for repository Actions secrets named STEAM_USERNAME and STEAM_CONFIG_VDF_B64. When both are absent, it does not perform a first-time anonymous install: it only reuses a previously published private image. This PR run reached that branch and failed because the repository had neither those secrets nor an existing image. Add both secrets in the repository's Settings > Secrets and variables > Actions, then rerun this workflow on the live-candidate-pack-validation branch. DEPOTDOWNLOADER_ACCOUNT_B64 may also be needed if the upstream builder requests it. Never put Steam credentials in files, logs, issues, or this chat. The Workshop mods themselves are downloaded anonymously by the upstream staging action.

The game image must remain private in GHCR because it contains proprietary game files. Do not publish it as a public container or upload its layers as workflow artifacts.

## Interpretation

A green live pack means that the specified feature suite passed on the exact game image and staged inputs recorded in that job. It does not establish compatibility with every mod version, every save, every setting, or every gameplay path. A red pack must be classified as infrastructure failure, startup/load failure, scenario assertion failure, static metadata finding, or provenance failure before any mod is blamed.

The seven candidate packs are deliberately complementary: control, single-family groups, cross-family combinations, and a maximum interaction set. This is an initial screening campaign, not exhaustive combinatorial coverage.
