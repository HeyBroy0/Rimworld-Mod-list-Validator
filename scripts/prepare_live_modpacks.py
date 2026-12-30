#!/usr/bin/env python3
"""Validate the pinned live modpack manifest and emit a GitHub Actions matrix."""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MANIFEST = ROOT / "validation" / "rimworld-1.6-live-modpacks.json"
SLUG = re.compile(r"^[a-z0-9][a-z0-9-]*$")
PACKAGE_ID = re.compile(r"^[A-Za-z0-9._-]+$")
IMPLICIT = {
    "ludeon.rimworld",
    "brrainz.harmony",
    "rimworks.rimlogging",
    "rimworks.pickle",
    "com.heybroy0.rimworldvalidator",
}


def norm(value: Any) -> str:
    return str(value or "").strip().casefold()


def load_and_validate(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("schemaVersion") != 1:
        raise ValueError("Unsupported manifest schemaVersion.")
    game = data.get("game", {})
    if game.get("version") != "1.6" or not game.get("steamBranch"):
        raise ValueError("This candidate matrix is explicitly pinned to RimWorld 1.6 and a Steam branch.")
    implicit = {norm(x) for x in data.get("implicitPackageIds", [])}
    if not IMPLICIT.issubset(implicit):
        raise ValueError("implicitPackageIds must include Core, Harmony, RimLogging, Pickle, and the harness.")
    shared = data.get("sharedWorkshopMods", [])
    shared_ids: set[str] = set()
    for item in shared:
        package_id = str(item.get("packageId", "")).strip()
        file_id = str(item.get("publishedFileId", "")).strip()
        if norm(package_id) not in implicit or not file_id.isdigit():
            raise ValueError(f"Invalid shared Workshop item: {item!r}.")
        if file_id in shared_ids:
            raise ValueError(f"Duplicate shared Workshop item: {file_id}.")
        shared_ids.add(file_id)
    packs = data.get("packs")
    if not isinstance(packs, list) or len(packs) != 7:
        raise ValueError("The live campaign must define exactly seven candidate packs.")
    seen_pack_ids: set[str] = set()
    for pack in packs:
        pack_id = str(pack.get("id", ""))
        if not SLUG.fullmatch(pack_id) or pack_id in seen_pack_ids:
            raise ValueError(f"Invalid or duplicate pack id: {pack_id!r}.")
        seen_pack_ids.add(pack_id)
        mods = pack.get("mods")
        if not isinstance(mods, list):
            raise ValueError(f"Pack {pack_id} needs a mods array.")
        package_ids: list[str] = []
        workshop_ids: list[str] = []
        positions: dict[str, int] = {}
        for index, mod in enumerate(mods):
            package_id = str(mod.get("packageId", "")).strip()
            file_id = str(mod.get("publishedFileId", "")).strip()
            if not mod.get("name") or not PACKAGE_ID.fullmatch(package_id):
                raise ValueError(f"Pack {pack_id} has an invalid mod name or packageId.")
            if not file_id.isdigit():
                raise ValueError(f"Pack {pack_id} has an invalid publishedFileId for {package_id}.")
            key = norm(package_id)
            if key in positions or key in implicit:
                raise ValueError(f"Pack {pack_id} repeats a packageId: {package_id}.")
            if file_id in workshop_ids:
                raise ValueError(f"Pack {pack_id} repeats Workshop item {file_id}.")
            positions[key] = index
            package_ids.append(package_id)
            workshop_ids.append(file_id)
        available = implicit | {norm(x) for x in package_ids}
        for index, mod in enumerate(mods):
            dependent = norm(mod["packageId"])
            requires = mod.get("requires", [])
            if not isinstance(requires, list):
                raise ValueError(f"{pack_id}/{dependent}: requires must be a list.")
            for required in requires:
                provider = norm(required)
                if provider not in available:
                    raise ValueError(f"{pack_id}/{dependent}: required package {required!r} is not in this pack or implicit set.")
                if provider in positions and positions[provider] >= index:
                    raise ValueError(f"{pack_id}: dependency {required} must appear before {mod['packageId']} in the staged list.")
    return data


def build_matrix(data: dict[str, Any]) -> dict[str, Any]:
    implicit = list(data["implicitPackageIds"])
    rows = []
    for index, pack in enumerate(data["packs"]):
        mods = pack["mods"]
        expected = implicit + [mod["packageId"] for mod in mods]
        workshop_mods = "\n".join(f"{mod['packageId']}:{mod['publishedFileId']}" for mod in mods)
        rows.append({
            "name": pack["id"],
            "display_name": pack["label"],
            "index": index,
            "workshop_mods": workshop_mods,
            "expected_package_ids": json.dumps(expected, separators=(",", ":")),
        })
    return {"include": rows}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--github-output", type=Path)
    parser.add_argument("--summary", type=Path)
    args = parser.parse_args()
    try:
        data = load_and_validate(args.manifest)
        matrix = build_matrix(data)
        serialized = json.dumps(matrix, separators=(",", ":"))
        if args.github_output:
            with args.github_output.open("a", encoding="utf-8") as handle:
                handle.write(f"matrix={serialized}\n")
        else:
            print(json.dumps(matrix, indent=2))
        if args.summary:
            lines = [
                "## Live RimWorld candidate matrix",
                "",
                f"Game: RimWorld {data['game']['version']} (Steam branch: {data['game']['steamBranch']})",
                "",
                "| Pack | Candidate mods |",
                "|---|---:|",
            ]
            lines.extend(f"| {pack['label']} | {len(pack['mods'])} |" for pack in data["packs"])
            with args.summary.open("a", encoding="utf-8") as handle:
                handle.write("\n".join(lines) + "\n")
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
        print(f"candidate matrix error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
