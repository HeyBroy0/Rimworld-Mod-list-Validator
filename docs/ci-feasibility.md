# GitHub Actions feasibility

## Conclusion

**Yes: the first live-game validator can run entirely online in GitHub Actions on Linux.** This is not just a theoretical approach. [RimWorks/mod-ci](https://github.com/RimWorks/mod-ci) already provides reusable workflows that build a RimWorld game image from Steam and run [Pickle](https://github.com/RimWorks/Rimworld-Pickle) test suites against a live game inside a container.

The recommended first implementation is to consume those workflows rather than immediately writing our own Steam installer, display setup, container lifecycle, and report-merging code.

## Existing workflow building blocks

### 1. Build or refresh the game image

Reusable workflow:

```yaml
uses: RimWorks/mod-ci/.github/workflows/game-image.yml@v5
```

It builds an image per selected Steam branch and returns image references keyed by game version. The image is pushed to a GitHub Container Registry package. The workflow can skip a rebuild when the Steam build ID has not changed, which is useful for keeping normal suite runs fast.

The game-image workflow documents these repository secrets:
- `STEAM_USERNAME`
- `STEAM_CONFIG_VDF_B64`
- `DEPOTDOWNLOADER_ACCOUNT_B64`

The exact secret requirements depend on how the image is built. Keep the game image package private unless its contents are known to be distributable. RimWorld's installed game files are licensed content and must not be published as a public container or uploaded as a public workflow artifact.

The upstream workflow serializes Steam login jobs because simultaneous sessions on one account can interfere with one another.

### 2. Run live-game tests

Reusable workflow:

```yaml
uses: RimWorks/mod-ci/.github/workflows/pickle-suite.yml@v5
```

It builds/stages the test mod and dependencies, runs the game in a container, launches Pickle in autorun mode, reads the test outcome from its report, and publishes artifacts/job summaries.

Important inputs include:
- `mod-name` and `mod-package-id` for the validator harness;
- `game-image` or `game-branch`;
- `workshop-mods`, using `packageId:publishedFileId` pairs;
- `mod-sets` for several named mod combinations;
- `suite-filter` to choose scenarios;
- `run-timeout` and `timeout-minutes`.

The upstream reusable workflow currently documents Linux as its supported platform. Treat Windows/Proton as a later, separate runner project rather than assuming the same test workflow supports it.

### 3. Headless display and UI automation

RimWorld still needs a display in an unattended Linux run. Pickle's CI documentation specifies Xvfb or a container that provides a display. The gamecrate-based workflow is designed around that live-game container.

Pickle does not require a desktop automation agent for supported widgets: its test steps dispatch events to game UI controls from inside the game. This is why it can exercise real menus and widgets in a headless CI job.

## Suggested workflow shape

This is a design sketch, not a ready-to-run workflow. It assumes the validator harness mod and its profile manifest have been implemented and the selected mods are available to the run.

```yaml
name: RimWorld mod-list validation

on:
  workflow_dispatch:
  push:
    branches: [main]
    paths:
      - "manifest/**"
      - "harness/**"
      - "src/**"
      - ".github/workflows/**"
  schedule:
    - cron: "0 8 * * 1"

permissions:
  contents: read

jobs:
  game-image:
    uses: RimWorks/mod-ci/.github/workflows/game-image.yml@v5
    permissions:
      contents: read
      packages: write
    with:
      artifact-prefix: validator-game-image
      image: ghcr.io/${{ github.repository_owner }}/rimworld-validator-game
      branches: |
        1.6=version-1.6.x
    secrets:
      STEAM_USERNAME: ${{ secrets.STEAM_USERNAME }}
      STEAM_CONFIG_VDF_B64: ${{ secrets.STEAM_CONFIG_VDF_B64 }}
      DEPOTDOWNLOADER_ACCOUNT_B64: ${{ secrets.DEPOTDOWNLOADER_ACCOUNT_B64 }}

  live-suite:
    needs: game-image
    uses: RimWorks/mod-ci/.github/workflows/pickle-suite.yml@v5
    permissions:
      contents: read
      packages: write
      actions: read
    with:
      game-image: ${{ fromJSON(needs.game-image.outputs.image-refs)['1.6'] }}
      game-version: "1.6"
      mod-name: "RimWorld Mod List Validator"
      mod-package-id: "example.validator.harness"
      build-command: dotnet build Validator.slnx -c Release
      suite-filter: "Validator"
      run-timeout: 30
      timeout-minutes: 50
    secrets:
      STEAM_USERNAME: ${{ secrets.STEAM_USERNAME }}
      STEAM_CONFIG_VDF_B64: ${{ secrets.STEAM_CONFIG_VDF_B64 }}
      DEPOTDOWNLOADER_ACCOUNT_B64: ${{ secrets.DEPOTDOWNLOADER_ACCOUNT_B64 }}
```

Before using this sketch, the repository still needs:
- the real game branch/build selection;
- the C# harness mod and its package ID;
- a resolved mod profile and a staging mechanism for its contents;
- an explicit `workshop-mods` list or a gamecrate profile for Workshop mods;
- artifact collection for the raw logs and consolidated static-analysis report.

Do not guess a game's version from a mod's metadata. The selected game version must be an explicit input, and each mod must be checked against it.

## How much can run on GitHub-hosted infrastructure?

| Check | Online hosted runner? | Notes |
|---|---|---|
| Parse `ModsConfig.xml` and `About.xml` | Yes | Fast; no game install or secrets needed |
| Dependency/load-order checks | Yes | Can run on every pull request |
| Static assembly/content inventory | Yes | No game process required |
| Build the C# harness | Yes | Needs version-matched game reference assemblies |
| Reach main menu and load mods | Yes | Live game image and display container required |
| Generate a deterministic test world | Yes | Use Quickstarts |
| Exercise supported UI/gameplay scenarios | Yes | Use Pickle in the live game |
| Capture logs, screenshots, JUnit/HTML reports | Yes | Upload artifacts even on failure |
| Automatic bisection | Yes, in principle | Potentially many expensive game launches; begin with manual dispatch |
| Test every platform identically | Not yet | The referenced Pickle reusable workflow documents Linux support |

## Security and account constraints

1. **Forked pull requests do not receive repository secrets.** Run static checks on all pull requests. Run Steam-backed live tests on trusted branches, manually dispatched workflows, or an approved protected environment. Do not use `pull_request_target` to check out and execute untrusted pull-request code while exposing Steam credentials.
2. **Keep proprietary game images private.** Publish the game image only to a private GHCR package with narrowly scoped package permissions. Do not include installed game files in public artifacts.
3. **Keep credentials out of artifacts.** Never upload Steam config files, account state, cookies, or authentication logs. Mask sensitive values before printing them.
4. **Avoid parallel Steam sessions for one account.** Reuse the upstream concurrency design or prebuild the game image once and let test jobs pull it.
5. **Treat mod downloads as mutable inputs.** Workshop items may update. Resolve them before the run, calculate content hashes, and use the same staged files throughout all trials.
6. **Separate infrastructure failures from mod failures.** A Steam outage, missing image, Xvfb startup failure, or test timeout before the game starts is not evidence that a mod is broken.

See the current [GitHub Actions documentation for secrets and forked pull requests](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows) and [GitHub-hosted runners](https://docs.github.com/en/actions/reference/runners/github-hosted-runners).

## Cost and runtime strategy

Do not launch the game for every trivial change. Use a staged pipeline:

- Every PR: static preflight, unit tests for parsers/rules/reporting, and build checks.
- Trusted branch or manual dispatch: one full-profile Quickstarts smoke run and the compact Pickle baseline suite.
- Nightly/weekly: broader scenario coverage and comparison against named mod sets.
- Manual diagnostic run: dependency-aware bisection after a reproducible failure.

Cache the game image by Steam build ID. Cache mod archives only when the cache key includes the exact profile and content hashes. Keep runtime test concurrency low until actual execution times are measured.
