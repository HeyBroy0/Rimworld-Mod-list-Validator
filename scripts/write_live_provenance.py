#!/usr/bin/env python3
"""Hash the exact Workshop snapshots and staged files used by one live validation leg."""
from __future__ import annotations

import argparse
import hashlib
import json
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def tree_hash(root: Path) -> dict[str, str]:
    return {
        str(path.relative_to(root)).replace("\\", "/"): sha256_file(path)
        for path in sorted(root.rglob("*"))
        if path.is_file() and not path.is_symlink()
    }


def read_package_id(about: Path) -> str | None:
    if not about.is_file():
        return None
    try:
        root = ET.parse(about).getroot()
        node = root.find("packageId")
        return (node.text or "").strip() if node is not None else None
    except ET.ParseError:
        return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--pack-id", required=True)
    parser.add_argument("--mods-root", type=Path, required=True)
    parser.add_argument("--workshop-root", type=Path, required=True)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    packs = [pack for pack in manifest["packs"] if pack["id"] == args.pack_id]
    if len(packs) != 1:
        parser.error(f"unknown pack id: {args.pack_id}")
    pack = packs[0]
    missing: list[str] = []
    workshop_records: list[dict[str, Any]] = []
    shared_mods = [dict(mod, source="shared") for mod in manifest.get("sharedWorkshopMods", [])]
    candidate_mods = [dict(mod, source="candidate") for mod in pack["mods"]]
    for mod in shared_mods + candidate_mods:
        root = args.workshop_root / str(mod["publishedFileId"])
        about = root / "About" / "About.xml"
        observed_id = read_package_id(about)
        record = {
            "name": mod["name"],
            "source": mod["source"],
            "expectedPackageId": mod["packageId"],
            "publishedFileId": str(mod["publishedFileId"]),
            "present": root.is_dir(),
            "observedPackageId": observed_id,
        }
        if not root.is_dir() or observed_id is None or observed_id.casefold() != mod["packageId"].casefold():
            missing.append(f"{mod['name']} ({mod['publishedFileId']}): expected {mod['packageId']}, observed {observed_id or 'no About.xml'}")
        else:
            record["fileHashes"] = tree_hash(root)
        workshop_records.append(record)

    staged_records = []
    if args.mods_root.is_dir():
        for child in sorted(args.mods_root.iterdir()):
            if child.is_dir():
                staged_records.append({"folder": child.name, "fileHashes": tree_hash(child)})
    report = {
        "schemaVersion": 1,
        "packId": pack["id"],
        "gameVersion": manifest["game"]["version"],
        "workshopMods": workshop_records,
        "stagedMods": staged_records,
        "modsConfigPresent": args.config.is_file(),
        "modsConfigSha256": sha256_file(args.config) if args.config.is_file() else None,
        "missingOrMismatchedWorkshopMods": missing,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if missing or not args.config.is_file():
        print("provenance incomplete: " + "; ".join(missing or ["ModsConfig.xml missing"]))
        return 1
    print(f"recorded hashes for {len(workshop_records)} Workshop mods in {pack['id']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
