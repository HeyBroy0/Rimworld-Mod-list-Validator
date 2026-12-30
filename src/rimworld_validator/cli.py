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

    analyze = subparsers.add_parser(
        "analyze-profile", help="analyze About.xml, RimSort rules, dependencies, and load order"
    )
    analyze.add_argument("input", type=Path, help="path to ModsConfig.xml")
    analyze.add_argument("--mods-dir", action="append", default=[], help="installed mod root; may be repeated")
    analyze.add_argument("--community-rules", type=Path, help="RimSort communityRules.json")
    analyze.add_argument("--no-community-rules", action="store_true", help="disable bundled community rules")
    analyze.add_argument("--user-rules", type=Path, help="RimSort userRules.json, extended with manualOrder/ignoreRules")
    analyze.add_argument("--steam-db", type=Path, help="RimSort Steam Workshop database JSON")
    analyze.add_argument("--algorithm", choices=("topological", "rimpy"), default="topological")
    analyze.add_argument("--no-infer-dependency-order", action="store_true")
    analyze.add_argument("--strict-cycles", action="store_true", help="return exit code 3 if any ordering edge was rejected")
    analyze.add_argument("--output", type=Path, help="write the full JSON report to this path")
    analyze.add_argument("--format", choices=("text", "json"), default="text")

    ingest = subparsers.add_parser(
        "ingest-workshop", help="resolve and download public active Workshop mods with anonymous SteamCMD"
    )
    ingest.add_argument("input", type=Path, help="ModsConfig.xml profile")
    ingest.add_argument("--steam-db", type=Path, required=True, help="RimPy/RimSort-compatible SteamDB JSON")
    ingest.add_argument("--workshop-root", type=Path, default=Path(".workshop-cache"))
    ingest.add_argument("--steamcmd", help="SteamCMD executable path; defaults to PATH lookup")
    ingest.add_argument("--timeout", type=int, default=900)
    ingest.add_argument("--retries", type=int, default=2)
    ingest.add_argument("--output", type=Path, default=Path("reports/workshop-ingestion.json"))
    ingest.add_argument("--analysis-output", type=Path, default=Path("reports/workshop-analysis.json"))
    ingest.add_argument("--format", choices=("text", "json"), default="text")
    ingest.add_argument("--algorithm", choices=("topological", "rimpy"), default="topological")
    ingest.add_argument("--community-rules", type=Path)
    ingest.add_argument("--no-community-rules", action="store_true")

    refresh = subparsers.add_parser(
        "update-community-rules", help="refresh the bundled RimSort CC0 Community Rules snapshot"
    )
    refresh.add_argument("--output", type=Path, help="optional destination; defaults to databases/communityRules.json")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "update-community-rules":
        from .static_analyzer import update_community_rules
        try:
            result = update_community_rules(args.output)
        except (ValueError, OSError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        print(f"Updated {result['path']}: {result['entries']} rules, timestamp {result['timestamp']}, {result['bytes']} bytes.")
        return 0

    if args.command == "ingest-workshop":
        from .static_analyzer import analyze_profile
        from .workshop import WorkshopIngestionError, ingest_profile, write_ingestion_manifest
        try:
            report = ingest_profile(
                args.input, args.steam_db, args.workshop_root,
                steamcmd=args.steamcmd, timeout_seconds=args.timeout, retries=args.retries,
            )
            write_ingestion_manifest(report, args.output)
            print(f"Workshop ingestion: {report['verifiedCount']}/{report['activePackageCount']} verified; manifest: {args.output}")
            if report["verifiedCount"]:
                analysis = analyze_profile(
                    args.input, [Path(x["path"]).parent for x in report["items"]
                                 if x.get("status") == "verified"],
                    community_rules_path=args.community_rules,
                    steam_db_path=args.steam_db,
                    algorithm=args.algorithm,
                    use_bundled_community_rules=not args.no_community_rules,
                )
                analysis["workshopIngestionManifest"] = str(args.output)
                analysis["workshopIngestionComplete"] = report["complete"]
                args.analysis_output.parent.mkdir(parents=True, exist_ok=True)
                args.analysis_output.write_text(json.dumps(analysis, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
                print(f"Static analysis: {analysis['metadataCount']} metadata records; report: {args.analysis_output}")
        except (WorkshopIngestionError, ValueError, OSError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        return 0 if report["complete"] else 4

    if args.command == "analyze-profile":
        from .static_analyzer import analyze_profile
        try:
            report = analyze_profile(
                args.input,
                args.mods_dir,
                community_rules_path=args.community_rules,
                user_rules_path=args.user_rules,
                steam_db_path=args.steam_db,
                algorithm=args.algorithm,
                infer_dependency_order=not args.no_infer_dependency_order,
                use_bundled_community_rules=not args.no_community_rules,
            )
        except (ValueError, OSError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        report_json = json.dumps(report, indent=2, ensure_ascii=False) + "\n"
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
            summary = report["summary"]
            print(f"RimWorld {report['gameVersion']} — static profile analysis ({report['algorithm']})")
            print(f"Mods: {report['originalModCount']} original, {report['sortedModCount']} sorted, {report['metadataCount']} metadata records")
            print(f"Findings: {summary['errors']} errors, {summary['warnings']} warnings, {summary['rejectedOrderEdges']} rejected ordering edges")
            print("Sorted order:")
            for index, package_id in enumerate(report["sortedMods"], 1):
                print(f"  {index:>3}. {package_id} [tier {report['tierByMod'].get(package_id, 2)}]")
            for finding in report["findings"]:
                print(f"  ! {finding['severity']} {finding['category']} {', '.join(finding['mods'])}: {finding['message']}")
            if args.output:
                print(f"JSON report: {args.output}")
        if args.strict_cycles and report["rejectedOrderingRules"]:
            return 3
        return 0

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
