# Static profile analyzer and candidate resolver

## What is implemented

The project now has two distinct static components.

1. **Candidate resolver** — consumes an explicit JSON candidate manifest, closes required dependencies, chooses alternatives by priority, honours explicit hard exclusions, and explains the selected/excluded set.
2. **Profile analyzer** — reads a real RimWorld ModsConfig.xml, scans supplied mod roots for About.xml, imports RimSort-style community and user rules, optionally reads the Steam Required-item database, checks dependency/version/incompatibility declarations, and proposes a stable order.

The profile analyzer does not modify ModsConfig.xml and does not launch RimWorld. Its output is a report, not a compatibility certification.

## Run profile analysis

Install from a local clone:

    python -m pip install -e .

Then provide the actual game Mods folder and Workshop content folder. The checked-in synthetic cycle example can be run first to verify the workflow:

    rimworld-mod-validator analyze-profile ModsConfig.xml \
      --mods-dir "/path/to/RimWorld/Mods" \
      --mods-dir "/path/to/steamapps/workshop/content/294100" \
      --algorithm topological --output report.json --format json

Repeat \`--mods-dir\` for additional local mod roots. To try the alphabetical-priority ordering:

    rimworld-mod-validator analyze-profile ModsConfig.xml --mods-dir "/path/to/mods" --algorithm rimpy

Optional inputs:

- \`--community-rules path/to/communityRules.json\` to use a specific rules snapshot.
- \`--no-community-rules\` to disable the bundled snapshot.
- \`--user-rules path/to/userRules.json\` to add local rules and manual cycle resolution.
- \`--steam-db path/to/steamDB.json\` to include Workshop Required-item information.
- \`--no-infer-dependency-order\` to disable low-priority dependency ordering hints.
- \`--strict-cycles\` to return exit code 3 when an ordering rule had to be rejected.

## Relationship semantics

- Required dependency absent from active mods: error finding.
- Conditional dependency: checked only when the declared \`MayRequire\`, \`MayRequireAnyOf\`, or \`MayRequireAllOf\` condition applies.
- Alternative package ID: accepted as a dependency provider when the primary package ID is not active.
- \`loadAfter\` / \`loadBefore\`: directional ordering constraints.
- \`forceLoadAfter\` / \`forceLoadBefore\`: additive About.xml order constraints.
- \`incompatibleWith\`: warning finding, not an automatic exclusion and not proof of a reproduced runtime crash.
- Community/user \`loadTop\` / \`loadBottom\`: RimSort-style tier preference inputs.
- Steam Required item: missing-item warning or low-priority dependency ordering hint if the provided DB maps it to a package ID.

## Cycle resolution and manual override

The source precedence is Manual (500), User (400), Community (300), About.xml (200), inferred dependency order (100), and Steam Required item (90). Rules are processed strongest first. If a new rule closes a cycle, that edge is rejected, and the report records the exact source, reason, priority, and cycle path.

The four tiers are preferences in the ready queue; they never override a retained directed rule. The \`topological\` mode breaks ties by tier and submitted profile order. The \`rimpy\` mode breaks ties by tier and display name, then original order. Both use Kahn's algorithm and therefore preserve every accepted edge.

A user rules file can add a manual sequence and suppress one stale edge:

    {
      "rules": {},
      "manualOrder": [
        "author.progression",
        "mrk.architectmenuoptimizer"
      ],
      "ignoreRules": [
        {
          "source": "community",
          "before": "mrk.architectmenuoptimizer",
          "after": "author.progression"
        }
      ]
    }

Replace the example IDs and direction with the exact edge and cycle shown in the report. Do not remove a mod just to make the sorter finish; inspect the rejected edge and choose a targeted override where justified.

## Community database

A pinned CC0 RimSort Community Rules snapshot is bundled in \`databases/communityRules.json\`. Its provenance is recorded in [databases/README.md](../databases/README.md). Refresh it deliberately with:

    rimworld-mod-validator update-community-rules

Record \`communityRulesTimestamp\` when comparing reports across database revisions.

## Limitations

- Metadata analysis requires the corresponding mod folders. A ModsConfig.xml contains package IDs and order but not the metadata needed to infer order/dependencies.
- Static declarations and ordering rules are evidence, not runtime compatibility proof.
- The selector is not an exact maximum-weight optimizer yet.
- Assembly/Def/XML overlap inventory and live game tests are future work.
