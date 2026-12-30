#!/usr/bin/env python3
"""Run a synthetic RimWorld profile through static analysis and retry-policy simulation.

This harness never downloads mods or launches RimWorld. Fixture package IDs are synthetic.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from rimworld_validator.static_analyzer import analyze_profile  # noqa: E402

CORE_PACKAGE_IDS = {
    "ludeon.rimworld", "ludeon.rimworld.royalty", "ludeon.rimworld.ideology",
    "ludeon.rimworld.biotech", "ludeon.rimworld.anomaly", "ludeon.rimworld.odyssey",
}


def _pid(value: Any) -> str:
    return str(value or "").strip().casefold()


def _dependency_targets(dependency: Any) -> list[str]:
    if isinstance(dependency, str):
        return [_pid(dependency)] if _pid(dependency) else []
    if not isinstance(dependency, dict):
        return []
    values = [dependency.get("packageId"), *dependency.get("alternativePackageIds", [])]
    return list(dict.fromkeys(x for x in (_pid(v) for v in values) if x))


def validate_pack_definition(pack: dict[str, Any]) -> None:
    if not isinstance(pack, dict) or not pack.get("id"):
        raise ValueError("Each pack needs a non-empty id.")
    mods = pack.get("mods")
    if not isinstance(mods, list) or not mods:
        raise ValueError(f"Pack {pack.get('id')} needs a non-empty mods array.")
    ids = [_pid(mod.get("packageId")) for mod in mods if isinstance(mod, dict)]
    if len(ids) != len(mods) or any(not x for x in ids):
        raise ValueError(f"Pack {pack['id']} contains a malformed mod entry.")
    if len(ids) != len(set(ids)):
        raise ValueError(f"Pack {pack['id']} contains duplicate package IDs.")
    if "ludeon.rimworld" not in ids:
        raise ValueError(f"Pack {pack['id']} must include ludeon.rimworld.")
    allowed = {"success", "load_error"}
    if pack.get("startupSimulation", {}).get("initialStatus", "success") not in allowed:
        raise ValueError(f"Pack {pack['id']} has an invalid initialStatus.")
    for step in pack.get("retrySteps", []):
        if step.get("resultAfterRemoval") not in allowed or not isinstance(step.get("reportedPackageIds"), list):
            raise ValueError(f"Pack {pack['id']} has an invalid retry step.")


def _append_list(parent: ET.Element, tag: str, values: Iterable[Any]) -> None:
    values = list(values)
    if values:
        node = ET.SubElement(parent, tag)
        for value in values:
            ET.SubElement(node, "li").text = str(value)


def render_about_xml(mod: dict[str, Any]) -> str:
    root = ET.Element("ModMetaData")
    ET.SubElement(root, "name").text = str(mod.get("name") or mod["packageId"])
    ET.SubElement(root, "packageId").text = _pid(mod["packageId"])
    _append_list(root, "supportedVersions", mod.get("supportedVersions", ["1.6"]))
    dependencies = mod.get("dependencies", [])
    if dependencies:
        dep_root = ET.SubElement(root, "modDependencies")
        for dependency in dependencies:
            item = ET.SubElement(dep_root, "li")
            if isinstance(dependency, str):
                ET.SubElement(item, "packageId").text = _pid(dependency)
            else:
                ET.SubElement(item, "packageId").text = _pid(dependency.get("packageId"))
                _append_list(item, "alternativePackageIds", dependency.get("alternativePackageIds", []))
                if dependency.get("displayName"):
                    ET.SubElement(item, "displayName").text = str(dependency["displayName"])
    _append_list(root, "loadAfter", mod.get("loadAfter", []))
    _append_list(root, "loadBefore", mod.get("loadBefore", []))
    _append_list(root, "incompatibleWith", mod.get("incompatibleWith", []))
    if mod.get("loadTop"):
        ET.SubElement(root, "loadTop")
    if mod.get("loadBottom"):
        ET.SubElement(root, "loadBottom")
    return ET.tostring(root, encoding="unicode")


def render_profile(active_ids: list[str], game_version: str) -> str:
    root = ET.Element("ModsConfigData")
    ET.SubElement(root, "version").text = game_version
    active = ET.SubElement(root, "activeMods")
    for package_id in active_ids:
        ET.SubElement(active, "li").text = package_id
    ET.SubElement(root, "knownExpansions")
    return '<?xml version="1.0" encoding="utf-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n"


def _write_inputs(pack: dict[str, Any], output: Path, version: str) -> tuple[Path, Path, Path]:
    mods_root = output / "fixture-mods"
    for mod in pack["mods"]:
        package_id = _pid(mod["packageId"])
        if package_id in CORE_PACKAGE_IDS:
            continue
        about = mods_root / package_id / "About" / "About.xml"
        about.parent.mkdir(parents=True, exist_ok=True)
        about.write_text(render_about_xml(mod), encoding="utf-8")
    community = output / "communityRules.json"
    community.write_text(
        json.dumps({"timestamp": 0, "rules": pack.get("communityRules", {})}, indent=2) + "\n",
        encoding="utf-8",
    )
    original = output / "ModsConfig.original.xml"
    original.write_text(render_profile([_pid(m["packageId"]) for m in pack["mods"]], version), encoding="utf-8")
    return original, mods_root, community


def _required_by(mods: list[dict[str, Any]], active: set[str]) -> dict[str, list[str]]:
    result: dict[str, list[str]] = {}
    for mod in mods:
        dependent = _pid(mod["packageId"])
        if dependent not in active:
            continue
        for dependency in mod.get("dependencies", []):
            for provider in _dependency_targets(dependency):
                if provider in active and provider != dependent:
                    result.setdefault(provider, []).append(dependent)
    return result


def choose_retry_candidate(
    reported_package_ids: list[str], mods: list[dict[str, Any]], active_ids: Iterable[str]
) -> tuple[str | None, str]:
    """Only select one exact, unprotected, non-provider candidate; otherwise request review."""
    active = {_pid(x) for x in active_ids}
    by_id = {_pid(mod["packageId"]): mod for mod in mods}
    evidence = list(dict.fromkeys(_pid(x) for x in reported_package_ids if _pid(x)))
    matching = [x for x in evidence if x in active and x in by_id]
    if not matching:
        return None, "no-active-package-matches-diagnostic-evidence"
    required_by = _required_by(mods, active)
    eligible, blocked = [], {}
    for package_id in matching:
        mod = by_id[package_id]
        if mod.get("protected") or package_id in CORE_PACKAGE_IDS or package_id.startswith("ludeon."):
            blocked[package_id] = "protected-core-or-explicitly-protected"
        elif required_by.get(package_id):
            blocked[package_id] = "required-by-active-package:" + ",".join(sorted(required_by[package_id]))
        else:
            eligible.append(package_id)
    if len(eligible) == 1:
        return eligible[0], "single-exact-diagnostic-reference;not-required-by-another-active-package"
    if len(eligible) > 1:
        return None, "ambiguous-diagnostic-evidence:" + ",".join(eligible)
    return None, "no-safe-candidate:" + ";".join(f"{k}={v}" for k, v in sorted(blocked.items()))


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _analyze(profile: Path, mods_root: Path, community: Path, destination: Path) -> dict[str, Any]:
    report = analyze_profile(
        profile, [mods_root], community_rules_path=community, algorithm="rimpy",
        use_bundled_community_rules=False,
    )
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return report


def run_pack(pack: dict[str, Any], output_dir: Path, game_version: str = "1.6.4850 rev645") -> dict[str, Any]:
    validate_pack_definition(pack)
    output_dir.mkdir(parents=True, exist_ok=True)
    original, mods_root, community = _write_inputs(pack, output_dir, game_version)
    original_ids = [_pid(mod["packageId"]) for mod in pack["mods"]]
    active_ids = list(original_ids)
    original_report = _analyze(original, mods_root, community, output_dir / "static-analysis-original.json")
    initial = pack.get("startupSimulation", {}).get("initialStatus", "success")
    simulated = initial
    final_report = original_report
    final_profile = original
    history: list[dict[str, Any]] = []
    removed: list[str] = []

    if initial == "success":
        result = "static_findings" if original_report["summary"]["errors"] else "synthetic_pass"
    else:
        result = "unresolved_failure"
        for number, step in enumerate(pack.get("retrySteps", [])[:5], start=1):
            candidate, reason = choose_retry_candidate(step["reportedPackageIds"], pack["mods"], active_ids)
            record: dict[str, Any] = {
                "attempt": number, "reportedPackageIds": step["reportedPackageIds"],
                "candidatePackageId": candidate, "selectionReason": reason,
            }
            if candidate is None:
                record["outcome"] = "human-review-required"
                history.append(record)
                result = "needs_human_review"
                break
            active_ids.remove(candidate)
            removed.append(candidate)
            attempt_dir = output_dir / "retries" / f"attempt-{number}"
            final_profile = attempt_dir / "ModsConfig.xml"
            attempt_dir.mkdir(parents=True, exist_ok=True)
            final_profile.write_text(render_profile(active_ids, game_version), encoding="utf-8")
            final_report = _analyze(
                final_profile, mods_root, community, attempt_dir / "static-analysis.json"
            )
            simulated = step["resultAfterRemoval"]
            record.update({
                "excludedPackageId": candidate, "resultAfterRemoval": simulated,
                "staticErrorsAfterRemoval": final_report["summary"]["errors"],
                "profileSha256": _sha256(final_profile),
            })
            history.append(record)
            if simulated == "success":
                result = "recovered_failure"
                break
        else:
            result = "unresolved_failure"

    (output_dir / "profile-used.xml").write_text(final_profile.read_text(encoding="utf-8"), encoding="utf-8")
    (output_dir / "retry-history.json").write_text(json.dumps(history, indent=2) + "\n", encoding="utf-8")
    lines = [
        f"Pack: {pack['id']}",
        "Mode: synthetic fixture; no RimWorld process was launched.",
        f"Initial simulated startup status: {initial}",
        f"Final simulated startup status: {simulated}",
        f"Validation result: {result}",
    ]
    for entry in history:
        lines.append(
            f"Attempt {entry['attempt']}: candidate={entry.get('candidatePackageId') or 'none'}; "
            f"reason={entry['selectionReason']}; "
            f"outcome={entry.get('resultAfterRemoval', entry.get('outcome', 'not-run'))}"
        )
    (output_dir / "simulation.log").write_text("\n".join(lines) + "\n", encoding="utf-8")

    hash_paths = [original, community, *sorted(mods_root.glob("*/About/About.xml"))]
    if final_profile != original:
        hash_paths.append(final_profile)
    hashes = {str(path.relative_to(output_dir)): _sha256(path) for path in hash_paths}
    (output_dir / "content-hashes.json").write_text(
        json.dumps(hashes, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    report = {
        "schemaVersion": 1,
        "packId": pack["id"],
        "packLabel": pack.get("label", pack["id"]),
        "description": pack.get("description", ""),
        "executionMode": "synthetic-retry-simulation",
        "runtimeExecutionPerformed": False,
        "gameVersionFixture": game_version,
        "originalPackageIds": original_ids,
        "finalPackageIds": active_ids,
        "removedPackageIds": removed,
        "initialSimulatedStartupStatus": initial,
        "finalSimulatedStartupStatus": simulated,
        "validationResult": result,
        "originalStaticSummary": original_report["summary"],
        "finalStaticSummary": final_report["summary"],
        "retryAttempts": history,
        "contentHashes": hashes,
        "expectedResult": pack.get("expectedResult"),
    }
    (output_dir / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    expected = pack.get("expectedResult")
    if expected and result != expected:
        raise AssertionError(f"Pack {pack['id']}: expected {expected!r}, got {result!r}.")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Run one synthetic profile validation fixture.")
    parser.add_argument("--pack-id", required=True)
    parser.add_argument("--fixture-file", type=Path, default=ROOT / "fixtures" / "validation-packs.json")
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    try:
        data = json.loads(args.fixture_file.read_text(encoding="utf-8"))
        if data.get("schemaVersion") != 1:
            raise ValueError("Unsupported fixture schemaVersion.")
        packs = {pack["id"]: pack for pack in data.get("packs", [])}
        if args.pack_id not in packs:
            raise ValueError(f"Unknown pack id {args.pack_id!r}.")
        report = run_pack(packs[args.pack_id], args.output_dir, data.get("gameVersion", "unknown"))
    except (OSError, ValueError, KeyError, json.JSONDecodeError, AssertionError) as exc:
        print(f"validation error: {exc}", file=sys.stderr)
        return 1
    print(
        f"{report['packId']}: {report['validationResult']} "
        f"(static errors={report['originalStaticSummary']['errors']}, "
        f"warnings={report['originalStaticSummary']['warnings']}, retries={len(report['retryAttempts'])})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
