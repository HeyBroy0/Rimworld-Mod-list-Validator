# RimSort/RimPy parity and sorting behavior

## What we reuse

The analyzer imports RimWorld mod metadata and the established external rule layers used by RimSort-style sorters:

- \`About/About.xml\`: package ID, name, supported game versions, required dependencies, alternative package IDs, conditional \`MayRequire*\` fields, \`loadAfter\`, \`loadBefore\`, \`forceLoadAfter\`, \`forceLoadBefore\`, and \`incompatibleWith\`.
- RimSort community database: package-level \`loadAfter\`, \`loadBefore\`, \`loadTop\`, \`loadBottom\`, and \`incompatibleWith\`.
- User rules: the same rule fields, with higher precedence.
- Steam Workshop database: Required-item edges and missing Required-item observations when a matching Workshop ID is known.
- User extensions: a \`manualOrder\` chain and targeted \`ignoreRules\` for a stale rule edge.

The Community Rules snapshot is separately attributed and licensed CC0; see [databases/README.md](../databases/README.md).

## Ordering algorithm

RimSort documents topological sorting and an alphabetical recursive dependency-insertion alternative. Its topological sorter detects a cycle rather than silently resolving contradictory rules; the alphabetical route is less reliable on complex graphs. RimPy also describes sorting from an alphabetical baseline while inserting prerequisites before dependents.

This project implements two deterministic priority queues over a directed acyclic graph:

- \`topological\`: four-tier preference, then the submitted order, then package ID.
- \`rimpy\`: four-tier preference, then mod display name alphabetically, then submitted order, then package ID.

Both use Kahn's topological algorithm, so every retained directed edge is guaranteed to be respected. The RimPy-inspired mode preserves the alphabetical-baseline intent without using recursive insertion that can accidentally violate a previously placed constraint.

## Rule precedence and cycle handling

Rules are processed in descending source precedence:

| Source | Priority | Meaning |
|---|---:|---|
| Manual order | 500 | Explicit user-specified order chain |
| User rules | 400 | Local user rule database |
| Community rules | 300 | RimSort Community Rules snapshot |
| About.xml | 200 | Mod-author metadata |
| Inferred dependency edge | 100 | Dependency-before-dependent ordering hint |
| Steam Required item | 90 | Low-priority Workshop hint |

When an edge would close a cycle, that edge is rejected, and the report stores its source, reason, priority, and full cycle path. Equal-priority rules prefer consistency with the submitted profile order, then use stable lexical tie-breaks. The chosen ordering is a best-effort order satisfying the strongest acyclic subset; it does not claim the rejected rule is wrong in every context.

Four tiers follow RimSort's general design: Core/DLC and their prerequisites, known frameworks/loadTop and their prerequisites, ordinary mods, and loadBottom with downstream dependents. Tiers are queue preferences only. A retained explicit edge always takes precedence over a tier preference.

## Handling a progression / Architect Menu cycle

Do not remove either mod from the saved profile merely to make a sorter run. Use the report's \`rejectedOrderingRules\` to identify the exact edge, source, and cycle. If a community or user rule is stale, either suppress that exact edge in \`userRules.json\` or add a \`manualOrder\` chain.

Example:

\`\`\`json
{
  "rules": {},
  "manualOrder": [
    "some.progression.package",
    "mrk.architectmenuoptimizer"
  ],
  "ignoreRules": [
    {
      "source": "community",
      "before": "mrk.architectmenuoptimizer",
      "after": "some.progression.package"
    }
  ]
}
\`\`\`

Package IDs and direction in this example must be replaced with the exact rejected edge reported by the analyzer. Do not copy the illustrative direction blindly. A manual sequence should only be used after inspecting the cycle path and deciding which edge is stale or too weak.

## Important limitations

- The analyzer only sees mod folders supplied via \`--mods-dir\`; it cannot infer unavailable About.xml files from a ModsConfig.xml package list.
- Workshop Required items are only checked when a Steam DB is supplied and the mod folder name provides a Workshop ID.
- Version-specific About.xml sections are selected for the profile's major/minor game version; unsupported or unusual metadata forms are reported/handled conservatively.
- Rule precedence and the four tiers are a reproducible policy, not a proof that a specific ordering is optimal for every mod list.
- \`incompatibleWith\` is reported as a declaration. It does not automatically remove a mod or establish a runtime failure.
- This is static ordering/metadata validation only. It does not start RimWorld or validate actual gameplay.
