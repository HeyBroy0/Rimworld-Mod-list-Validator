# First executable milestone

## What is implemented

The first runnable component is a dependency-aware candidate selector and static manifest validator. It is implemented in Python 3.11+ with no third-party runtime dependencies. It is deliberately separate from the eventual live-game test runner.

It currently supports:

- Importing the version, ordered activeMods entries, and knownExpansions from a RimWorld ModsConfig.xml without changing the file.
- A JSON manifest containing base mods, required mods, candidate mods, dependencies, priorities, explicit load-order constraints, and relationship rules.
- Transitive dependency inclusion and a clear error when a dependency is absent from the manifest/catalog.
- Four distinct relationship types: hard exclusions, alternative groups, overrides, and informational overlaps.
- Stable topological ordering and load-order cycle detection.
- Text and JSON resolution reports with a reason for each excluded candidate.
- Unit tests and an unprivileged GitHub Actions workflow. No Steam secrets or game binaries are needed for this stage.

## Import an existing profile

Install the package, then run:

    rimworld-mod-validator import-profile ModsConfig.xml --output profile.snapshot.json

The sourceLoadOrder array is copied in exactly the order found in activeMods. The importer does not assume that an imported list is a working or even reproducibly launchable profile; it is only a faithful snapshot of the file.

## Candidate manifest

See examples/alternatives-overrides.json for a complete small fixture. Its structure is:

    {
      "schemaVersion": 1,
      "gameVersion": "1.6.4850",
      "baseMods": ["ludeon.rimworld"],
      "requiredMods": ["example.framework"],
      "candidateMods": [
        {"packageId": "example.framework", "priority": 100},
        {"packageId": "example.examplemod", "priority": 10, "requires": ["example.framework"]}
      ],
      "rules": {
        "hardIncompatible": [],
        "alternativeGroups": [],
        "overrides": [],
        "overlaps": []
      }
    }

All rule entries require a human-readable reason and a source (defaulting to manifest). Rule references must point to a base or candidate package ID. Candidate priorities are integers; larger values are considered first. Equal priorities preserve the order in candidateMods.

### Relationship semantics

**hardIncompatible** is an explicit hard selection constraint. The resolver will not select both listed mods. This is not inferred from shared Defs, assemblies, XML patches, similar names, or an override. The source and reason should document why the policy is justified. A rule based on an observed runtime failure should only be promoted to this category after the failure is reproducible and minimized.

**alternativeGroups** expresses a one-of preference, often because two mods provide the same feature or role. The resolver keeps the highest-priority option and excludes the other as category alternative. This does not say they crash together or cannot technically coexist.

**overrides** is directional. Both the overrider and overridden mod are retained; an ordering edge puts the overridden mod before the overriding mod. This models intentional patches/replacements that should load after the content they replace. If other load-order edges contradict the override, the resulting cycle is an error to review, not a reason to silently drop either mod.

**overlaps** is informational. Both mods remain eligible and the report includes a content-overlap finding. Overlap alone does not imply incompatibility and adds no ordering edge.

An example rule set:

    {
      "hardIncompatible": [
        {"mods": ["author.mod-a", "author.mod-b"], "source": "reproduced-runtime-test", "reason": "The minimized pair fails the same scenario repeatedly."}
      ],
      "alternativeGroups": [
        {"id": "texture-choice", "mods": ["author.texture-a", "author.texture-b"], "source": "user-preference", "reason": "Choose one of two visual styles."}
      ],
      "overrides": [
        {"overrider": "author.compat-patch", "overridden": "author.main-mod", "source": "mod-author-documentation", "reason": "The patch intentionally replaces definitions from the main mod."}
      ],
      "overlaps": [
        {"mods": ["author.mod-x", "author.mod-y"], "source": "static-inventory", "reason": "Both contain files/definitions with the same target; inspect runtime behavior."}
      ]
    }

## Resolution behavior and limits

The current selection algorithm is deterministic priority-ordered greedy selection. It includes the transitive dependencies for each candidate, then checks hard exclusions and alternative groups against the selected set. This is explainable and fast but does not prove that the result has maximum cardinality or maximum total priority. A future solver can replace the selection policy behind the same manifest/report contract.

The ordering phase performs a stable topological sort. It enforces dependency edges, candidate loadAfter/loadBefore, explicit loadOrder preferences as tie-breakers, and override edges. A cycle causes a non-zero exit and lists the unresolved mods.

The current manifest is curated input. It does not yet parse About.xml, import RimSort community rules, inspect assemblies/Def patches, or determine actual runtime compatibility. Those facts must not be invented from the active mod IDs alone.

## Run locally

    python -m pip install -e .
    python -m unittest discover -s tests -v
    rimworld-mod-validator resolve examples/alternatives-overrides.json
    rimworld-mod-validator resolve examples/alternatives-overrides.json --format json --output report.json

The GitHub Actions workflow runs the same unit tests and executes the sample manifest on pushes and pull requests affecting the static resolver. The live-game workflow remains a later milestone because it needs a pinned game image, mod staging, and trusted Steam credentials.
