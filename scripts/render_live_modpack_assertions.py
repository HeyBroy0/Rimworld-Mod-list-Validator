#!/usr/bin/env python3
"""Generate pack-specific Pickle assertions for active mods and declared dependencies."""
from __future__ import annotations

import argparse
from pathlib import Path

from prepare_live_modpacks import load_and_validate, DEFAULT_MANIFEST


def render(pack: dict) -> str:
    packages = [
        "ludeon.rimworld",
        "brrainz.harmony",
        "RimWorks.RimLogging",
        "rimworks.pickle",
        "com.heybroy0.rimworldvalidator",
        *[mod["packageId"] for mod in pack["mods"]],
    ]
    lines = [
        "Feature: candidate package verification",
        "",
        "  Scenario: every selected package is active in RimWorld",
    ]
    for index, package_id in enumerate(packages):
        prefix = "Then" if index == 0 else "And"
        lines.append(f'    {prefix} mod "{package_id}" is loaded')
    for mod in pack["mods"]:
        for dependency in mod.get("requires", []):
            lines.append(f'    And mod "{dependency}" loads before "{mod["packageId"]}"')
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--pack-id", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    data = load_and_validate(args.manifest)
    matches = [pack for pack in data["packs"] if pack["id"] == args.pack_id]
    if len(matches) != 1:
        parser.error(f"unknown pack id: {args.pack_id}")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(render(matches[0]), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
