"""Typed domain models for the deterministic mod-set resolver."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal


RuleKind = Literal["hard-incompatible", "alternative", "override", "overlap"]


@dataclass(frozen=True)
class CandidateMod:
    package_id: str
    requires: tuple[str, ...] = ()
    load_after: tuple[str, ...] = ()
    load_before: tuple[str, ...] = ()
    priority: int = 0


@dataclass(frozen=True)
class PairRule:
    kind: Literal["hard-incompatible", "override", "overlap"]
    mods: tuple[str, str]
    source: str
    reason: str


@dataclass(frozen=True)
class AlternativeGroup:
    group_id: str
    mods: tuple[str, ...]
    source: str
    reason: str


@dataclass(frozen=True)
class ModManifest:
    game_version: str
    base_mods: tuple[str, ...]
    required_mods: tuple[str, ...]
    candidates: tuple[CandidateMod, ...]
    hard_incompatible: tuple[PairRule, ...] = ()
    alternative_groups: tuple[AlternativeGroup, ...] = ()
    overrides: tuple[PairRule, ...] = ()
    overlaps: tuple[PairRule, ...] = ()
    load_order: tuple[str, ...] = ()

    @property
    def candidate_by_id(self) -> dict[str, CandidateMod]:
        return {mod.package_id: mod for mod in self.candidates}

    @property
    def known_mods(self) -> set[str]:
        return set(self.base_mods) | set(self.candidate_by_id)


@dataclass(frozen=True)
class Exclusion:
    package_id: str
    category: str
    reason: str
    blocked_by: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, object]:
        return {
            "packageId": self.package_id,
            "category": self.category,
            "reason": self.reason,
            "blockedBy": list(self.blocked_by),
        }


@dataclass(frozen=True)
class Finding:
    kind: str
    mods: tuple[str, ...]
    source: str
    reason: str

    def to_dict(self) -> dict[str, object]:
        return {
            "type": self.kind,
            "mods": list(self.mods),
            "source": self.source,
            "reason": self.reason,
        }


@dataclass
class ResolutionReport:
    game_version: str
    selected_mods: list[str]
    excluded_mods: list[Exclusion] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    selection_strategy: str = (
        "deterministic priority-ordered greedy selection; not a proof of global optimality"
    )

    def to_dict(self) -> dict[str, object]:
        return {
            "schemaVersion": 1,
            "gameVersion": self.game_version,
            "selectedMods": self.selected_mods,
            "excludedMods": [item.to_dict() for item in self.excluded_mods],
            "findings": [item.to_dict() for item in self.findings],
            "selectionStrategy": self.selection_strategy,
            "orderingStrategy": "stable topological sort; dependency, load-order, and override edges are enforced",
        }
