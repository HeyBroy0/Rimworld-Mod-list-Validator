"""JSON manifest loading and validation."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .models import AlternativeGroup, CandidateMod, ModManifest, PairRule


_PACKAGE_ID = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]*$")


class ManifestError(ValueError):
    """Raised when a manifest is malformed or internally inconsistent."""


def load_manifest(path: str | Path) -> ModManifest:
    manifest_path = Path(path)
    try:
        raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ManifestError(f"Cannot read manifest '{manifest_path}': {exc}") from exc
    except json.JSONDecodeError as exc:
        raise ManifestError(f"Invalid JSON in '{manifest_path}': {exc}") from exc
    return parse_manifest(raw)


def parse_manifest(raw: Any) -> ModManifest:
    if not isinstance(raw, dict):
        raise ManifestError("Manifest root must be a JSON object.")
    if raw.get("schemaVersion") != 1:
        raise ManifestError("schemaVersion must be 1.")

    game_version = _non_empty_string(raw.get("gameVersion"), "gameVersion")
    base_mods = _string_list(raw.get("baseMods", []), "baseMods")
    required_mods = _string_list(raw.get("requiredMods", []), "requiredMods")
    load_order = _string_list(raw.get("loadOrder", []), "loadOrder")

    candidates_raw = raw.get("candidateMods", [])
    if not isinstance(candidates_raw, list):
        raise ManifestError("candidateMods must be an array.")
    candidates: list[CandidateMod] = []
    for index, item in enumerate(candidates_raw):
        where = f"candidateMods[{index}]"
        if not isinstance(item, dict):
            raise ManifestError(f"{where} must be an object.")
        package_id = _package_id(item.get("packageId"), f"{where}.packageId")
        priority = item.get("priority", 0)
        if isinstance(priority, bool) or not isinstance(priority, int):
            raise ManifestError(f"{where}.priority must be an integer.")
        candidates.append(
            CandidateMod(
                package_id=package_id,
                priority=priority,
                requires=tuple(_package_id_list(item.get("requires", []), f"{where}.requires")),
                load_after=tuple(_package_id_list(item.get("loadAfter", []), f"{where}.loadAfter")),
                load_before=tuple(_package_id_list(item.get("loadBefore", []), f"{where}.loadBefore")),
            )
        )

    _assert_unique(base_mods, "baseMods")
    _assert_unique(required_mods, "requiredMods")
    _assert_unique(load_order, "loadOrder")
    candidate_ids = [item.package_id for item in candidates]
    _assert_unique(candidate_ids, "candidateMods packageId values")
    for package_id in base_mods:
        if package_id in set(candidate_ids):
            raise ManifestError(f"'{package_id}' cannot be both a base mod and a candidate mod.")

    known = set(base_mods) | set(candidate_ids)
    for package_id in required_mods:
        if package_id not in known:
            raise ManifestError(f"requiredMods references unknown package ID '{package_id}'.")
    for package_id in load_order:
        if package_id not in known:
            raise ManifestError(f"loadOrder references unknown package ID '{package_id}'.")

    for candidate in candidates:
        for dependency in candidate.requires:
            if dependency not in known:
                raise ManifestError(
                    f"'{candidate.package_id}' requires '{dependency}', but it is not in baseMods or candidateMods."
                )
        for target in (*candidate.load_after, *candidate.load_before):
            if target not in known:
                raise ManifestError(
                    f"'{candidate.package_id}' has a load-order reference to unknown mod '{target}'."
                )

    rules_raw = raw.get("rules", {})
    if not isinstance(rules_raw, dict):
        raise ManifestError("rules must be an object.")

    hard = _parse_pair_rules(rules_raw.get("hardIncompatible", []), "hardIncompatible", known, "hard-incompatible")
    overrides = _parse_pair_rules(rules_raw.get("overrides", []), "overrides", known, "override", directed=True)
    overlaps = _parse_pair_rules(rules_raw.get("overlaps", []), "overlaps", known, "overlap")
    alternatives = _parse_alternative_groups(rules_raw.get("alternativeGroups", []), known)

    _assert_unique_rule_pairs(hard, "hardIncompatible")
    _assert_unique_rule_pairs(overrides, "overrides")
    _assert_unique_rule_pairs(overlaps, "overlaps")

    return ModManifest(
        game_version=game_version,
        base_mods=tuple(base_mods),
        required_mods=tuple(required_mods),
        candidates=tuple(candidates),
        hard_incompatible=tuple(hard),
        alternative_groups=tuple(alternatives),
        overrides=tuple(overrides),
        overlaps=tuple(overlaps),
        load_order=tuple(load_order),
    )


def _parse_pair_rules(
    value: Any,
    field: str,
    known: set[str],
    kind: str,
    *,
    directed: bool = False,
) -> list[PairRule]:
    if not isinstance(value, list):
        raise ManifestError(f"rules.{field} must be an array.")
    result: list[PairRule] = []
    for index, item in enumerate(value):
        where = f"rules.{field}[{index}]"
        if not isinstance(item, dict):
            raise ManifestError(f"{where} must be an object.")
        if directed:
            first = _package_id(item.get("overrider"), f"{where}.overrider")
            second = _package_id(item.get("overridden"), f"{where}.overridden")
        else:
            pair = _package_id_list(item.get("mods"), f"{where}.mods")
            if len(pair) != 2:
                raise ManifestError(f"{where}.mods must contain exactly two package IDs.")
            first, second = pair
        if first == second:
            raise ManifestError(f"{where} cannot refer to the same mod twice.")
        for package_id in (first, second):
            if package_id not in known:
                raise ManifestError(f"{where} references unknown package ID '{package_id}'.")
        result.append(
            PairRule(
                kind=kind,  # type: ignore[arg-type]
                mods=(first, second),
                source=_non_empty_string(item.get("source", "manifest"), f"{where}.source"),
                reason=_non_empty_string(item.get("reason"), f"{where}.reason"),
            )
        )
    return result


def _parse_alternative_groups(value: Any, known: set[str]) -> list[AlternativeGroup]:
    if not isinstance(value, list):
        raise ManifestError("rules.alternativeGroups must be an array.")
    groups: list[AlternativeGroup] = []
    seen_group_ids: set[str] = set()
    for index, item in enumerate(value):
        where = f"rules.alternativeGroups[{index}]"
        if not isinstance(item, dict):
            raise ManifestError(f"{where} must be an object.")
        group_id = _non_empty_string(item.get("id"), f"{where}.id")
        if group_id in seen_group_ids:
            raise ManifestError(f"Duplicate alternative group ID '{group_id}'.")
        seen_group_ids.add(group_id)
        mods = _package_id_list(item.get("mods"), f"{where}.mods")
        if len(mods) < 2:
            raise ManifestError(f"{where}.mods must contain at least two package IDs.")
        for package_id in mods:
            if package_id not in known:
                raise ManifestError(f"{where} references unknown package ID '{package_id}'.")
        if len(set(mods)) != len(mods):
            raise ManifestError(f"{where}.mods contains duplicates.")
        groups.append(
            AlternativeGroup(
                group_id=group_id,
                mods=tuple(mods),
                source=_non_empty_string(item.get("source", "manifest"), f"{where}.source"),
                reason=_non_empty_string(item.get("reason"), f"{where}.reason"),
            )
        )
    return groups


def _assert_unique_rule_pairs(rules: list[PairRule], field: str) -> None:
    seen: set[tuple[str, str]] = set()
    for rule in rules:
        pair = rule.mods if rule.kind == "override" else tuple(sorted(rule.mods))
        if pair in seen:
            raise ManifestError(f"rules.{field} contains duplicate rule for {pair}.")
        seen.add(pair)


def _assert_unique(values: list[str], field: str) -> None:
    seen: set[str] = set()
    for item in values:
        if item in seen:
            raise ManifestError(f"{field} contains duplicate package ID '{item}'.")
        seen.add(item)


def _non_empty_string(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ManifestError(f"{field} must be a non-empty string.")
    return value.strip()


def _package_id(value: Any, field: str) -> str:
    package_id = _non_empty_string(value, field)
    if not _PACKAGE_ID.fullmatch(package_id):
        raise ManifestError(f"{field} is not a valid package ID: '{package_id}'.")
    return package_id


def _string_list(value: Any, field: str) -> list[str]:
    if not isinstance(value, list):
        raise ManifestError(f"{field} must be an array.")
    result = [_non_empty_string(item, f"{field}[{index}]") for index, item in enumerate(value)]
    return result


def _package_id_list(value: Any, field: str) -> list[str]:
    items = _string_list(value, field)
    for index, item in enumerate(items):
        if not _PACKAGE_ID.fullmatch(item):
            raise ManifestError(f"{field}[{index}] is not a valid package ID: '{item}'.")
    return items
