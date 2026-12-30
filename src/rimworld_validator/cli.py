"""Command-line interface."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

from .manifest import ManifestError, load_manifest
from .profile import ProfileImportError, import_mods_config
from .resolver import ModResolver, ResolutionError


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="rimworld-mod-validator",
        description="Resolve a candidate RimWorld mod set using explicit rules and dependencies.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    resolve = subparsers.add_parser("resolve", help="build a deterministic proposed mod set")
    resolve.add_argument("manifest", type=Path, help="path to a schemaVersion 1 JSON manifest")
    resolve.add_argument("--output", type=Path, help="write JSON report to this path")
    resolve.add_argument("--format", choices=("text", "json"), default="text")

    import_profile = subparsers.add_parser(
        "import-profile", help="summarize and export a ModsConfig.xml profile snapshot"
    )
    import_profile.add_argument("input", type=Path, help="path to ModsConfig.xml")
    import_profile.add_argument("--output", type=Path, help="write the imported snapshot as JSON")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "import-profile":
        try:
            snapshot = import_mods_config(args.input)
        except ProfileImportError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        profile_json = json.dumps(snapshot.to_dict(), indent=2, ensure_ascii=False) + "\n"
        if args.output:
            try:
                args.output.parent.mkdir(parents=True, exist_ok=True)
                args.output.write_text(profile_json, encoding="utf-8")
            except OSError as exc:
                print(f"error: cannot write profile '{args.output}': {exc}", file=sys.stderr)
                return 2
        print(
            f"Imported RimWorld {snapshot.game_version}: "
            f"{len(snapshot.active_mods)} active entries, "
            f"{len(set(snapshot.active_mods))} unique package IDs, "
            f"{len(snapshot.known_expansions)} known expansions."
        )
        if snapshot.duplicate_package_ids:
            print("Duplicate package IDs: " + ", ".join(snapshot.duplicate_package_ids))
        print("The source order is preserved in sourceLoadOrder; no compatibility claim is made.")
        if args.output:
            print(f"JSON snapshot: {args.output}")
        return 0

    try:
        manifest = load_manifest(args.manifest)
        report = ModResolver(manifest).resolve()
    except (ManifestError, ResolutionError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    report_json = json.dumps(report.to_dict(), indent=2, ensure_ascii=False) + "\n"
    if args.output:
        try:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(report_json, encoding="utf-8")
        except OSError as exc:
            print(f"error: cannot write report '{args.output}': {exc}", file=sys.stderr)
            return 2

    if args.format == "json":
        print(report_json, end="")
    else:
        print(f"RimWorld {report.game_version} — proposed profile")
        print(f"Selected ({len(report.selected_mods)}):")
        for package_id in report.selected_mods:
            print(f"  + {package_id}")
        print(f"Excluded ({len(report.excluded_mods)}):")
        for item in report.excluded_mods:
            print(f"  - {item.package_id} [{item.category}]: {item.reason}")
        print(f"Findings ({len(report.findings)}):")
        for item in report.findings:
            print(f"  ! {item.kind} {', '.join(item.mods)}: {item.reason}")
        print(f"Strategy: {report.selection_strategy}")
        if args.output:
            print(f"JSON report: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
