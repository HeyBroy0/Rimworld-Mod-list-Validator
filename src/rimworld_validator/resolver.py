"""Deterministic, dependency-aware candidate selection and load ordering."""

from __future__ import annotations

import heapq
from collections import defaultdict

from .models import Exclusion, Finding, ModManifest, ResolutionReport


class ResolutionError(ValueError):
    """Raised when mandatory mods or load-order constraints cannot be resolved."""


class ModResolver:
    def __init__(self, manifest: ModManifest) -> None:
        self.manifest = manifest
        self.by_id = manifest.candidate_by_id
        self.selected: set[str] = set()
        self.excluded: dict[str, Exclusion] = {}

    def resolve(self) -> ResolutionReport:
        self.selected = set(self.manifest.base_mods)
        self.excluded = {}

        self._assert_constraints(self.selected, context="baseMods")

        # Required candidates are not silently dropped. A contradiction is a manifest error.
        for package_id in self.manifest.required_mods:
            self._include_required(package_id)

        original_position = {mod.package_id: index for index, mod in enumerate(self.manifest.candidates)}
        ordered_candidates = sorted(
            self.manifest.candidates,
            key=lambda mod: (-mod.priority, original_position[mod.package_id]),
        )
        for candidate in ordered_candidates:
            if candidate.package_id in self.selected:
                continue
            if candidate.package_id in self.excluded:
                continue
            try:
                closure = self._dependency_closure(candidate.package_id)
                trial = self.selected | closure
                self._assert_constraints(trial, context=candidate.package_id)
            except _Blocked as blocked:
                self.excluded[candidate.package_id] = Exclusion(
                    package_id=candidate.package_id,
                    category=blocked.category,
                    reason=blocked.reason,
                    blocked_by=blocked.blocked_by,
                )
                continue
            self.selected = trial

        ordered = self._topological_order()
        findings = self._selected_findings()
        return ResolutionReport(
            game_version=self.manifest.game_version,
            selected_mods=ordered,
            excluded_mods=[self.excluded[key] for key in sorted(self.excluded)],
            findings=findings,
        )

    def _include_required(self, package_id: str) -> None:
        try:
            closure = self._dependency_closure(package_id)
            self._assert_constraints(self.selected | closure, context=f"required mod '{package_id}'")
        except _Blocked as blocked:
            raise ResolutionError(
                f"Required mod '{package_id}' cannot be selected: {blocked.reason}"
            ) from blocked
        self.selected.update(closure)

    def _dependency_closure(self, root: str) -> set[str]:
        closure: set[str] = set()
        visiting: list[str] = []

        def visit(package_id: str) -> None:
            if package_id in self.selected or package_id in closure:
                return
            if package_id not in self.by_id:
                raise _Blocked(
                    category="missing-dependency",
                    reason=f"Required dependency '{package_id}' is not available in the candidate catalog or base profile.",
                    blocked_by=(package_id,),
                )
            if package_id in visiting:
                cycle = " -> ".join((*visiting, package_id))
                raise _Blocked(
                    category="dependency-cycle",
                    reason=f"Dependency cycle detected: {cycle}.",
                    blocked_by=tuple(visiting),
                )
            visiting.append(package_id)
            for dependency in self.by_id[package_id].requires:
                visit(dependency)
            visiting.pop()
            closure.add(package_id)

        visit(root)
        return closure

    def _assert_constraints(self, trial: set[str], *, context: str) -> None:
        for rule in self.manifest.hard_incompatible:
            first, second = rule.mods
            if first in trial and second in trial:
                raise _Blocked(
                    category="hard-incompatible",
                    reason=(
                        f"Hard exclusion between '{first}' and '{second}': {rule.reason} "
                        f"(source: {rule.source})."
                    ),
                    blocked_by=(first, second),
                )

        for group in self.manifest.alternative_groups:
            chosen = [package_id for package_id in group.mods if package_id in trial]
            if len(chosen) > 1:
                incumbent = [package_id for package_id in chosen if package_id in self.selected]
                blocked_by = tuple(incumbent or chosen[:-1])
                newcomers = [package_id for package_id in chosen if package_id not in self.selected]
                rejected = newcomers[-1] if newcomers else context
                raise _Blocked(
                    category="alternative",
                    reason=(
                        f"Alternative group '{group.group_id}' permits one choice; "
                        f"'{rejected}' was not selected because '{', '.join(blocked_by)}' "
                        f"already satisfies the group. This is a selection preference, "
                        f"not a claim that the mods crash together. Reason: {group.reason} "
                        f"(source: {group.source})."
                    ),
                    blocked_by=blocked_by,
                )

    def _topological_order(self) -> list[str]:
        nodes = set(self.selected)
        edges: dict[str, set[str]] = defaultdict(set)
        indegree = {node: 0 for node in nodes}

        def add_edge(before: str, after: str) -> None:
            if before == after or before not in nodes or after not in nodes:
                return
            if after not in edges[before]:
                edges[before].add(after)
                indegree[after] += 1

        for package_id in nodes:
            candidate = self.by_id.get(package_id)
            if candidate is None:
                continue
            for dependency in candidate.requires:
                add_edge(dependency, package_id)
            for dependency in candidate.load_after:
                add_edge(dependency, package_id)
            for later in candidate.load_before:
                add_edge(package_id, later)

        # An override is not an exclusion: both mods stay installed, with the overriding
        # mod ordered after the mod whose content/behavior it replaces.
        for rule in self.manifest.overrides:
            overrider, overridden = rule.mods
            add_edge(overridden, overrider)

        rank_order = list(self.manifest.load_order)
        rank_order.extend(self.manifest.base_mods)
        rank_order.extend(mod.package_id for mod in self.manifest.candidates)
        rank = {package_id: index for index, package_id in enumerate(dict.fromkeys(rank_order))}
        fallback_rank = len(rank)
        ready: list[tuple[int, str]] = []
        for node, degree in indegree.items():
            if degree == 0:
                heapq.heappush(ready, (rank.get(node, fallback_rank), node))

        ordered: list[str] = []
        while ready:
            _, node = heapq.heappop(ready)
            ordered.append(node)
            for target in sorted(edges[node], key=lambda item: (rank.get(item, fallback_rank), item)):
                indegree[target] -= 1
                if indegree[target] == 0:
                    heapq.heappush(ready, (rank.get(target, fallback_rank), target))

        if len(ordered) != len(nodes):
            cyclic = sorted(node for node, degree in indegree.items() if degree > 0)
            raise ResolutionError(
                "Load-order cycle among selected mods: " + ", ".join(cyclic)
            )
        return ordered

    def _selected_findings(self) -> list[Finding]:
        findings: list[Finding] = []
        for rule in self.manifest.overrides:
            if set(rule.mods) <= self.selected:
                overrider, overridden = rule.mods
                findings.append(
                    Finding(
                        kind="override-applied",
                        mods=(overridden, overrider),
                        source=rule.source,
                        reason=(
                            f"Both mods are retained; '{overrider}' is ordered after "
                            f"'{overridden}'. {rule.reason}"
                        ),
                    )
                )
        for rule in self.manifest.overlaps:
            if set(rule.mods) <= self.selected:
                findings.append(
                    Finding(
                        kind="content-overlap",
                        mods=rule.mods,
                        source=rule.source,
                        reason=(
                            "Both mods are retained. This overlap is informational and "
                            f"does not imply incompatibility. {rule.reason}"
                        ),
                    )
                )
        return findings


class _Blocked(Exception):
    def __init__(self, *, category: str, reason: str, blocked_by: tuple[str, ...]) -> None:
        super().__init__(reason)
        self.category = category
        self.reason = reason
        self.blocked_by = blocked_by
