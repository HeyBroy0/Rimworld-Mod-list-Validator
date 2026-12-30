"""Steam Workshop ingestion for public RimWorld Workshop items.

The module is deliberately a thin, auditable SteamCMD client. It never logs in
with a user account and never treats an item as trusted until its About.xml
packageId matches the requested profile entry.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Callable

APP_ID = "294100"


class WorkshopIngestionError(ValueError):
    """Raised when Workshop metadata or an item cannot be safely ingested."""


def load_steam_database(path: str | Path) -> dict[str, dict[str, Any]]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise WorkshopIngestionError("Steam database must be a JSON object.")
    database = payload.get("database", payload)
    if not isinstance(database, dict):
        raise WorkshopIngestionError("Steam database has no object-valued 'database' field.")
    result: dict[str, dict[str, Any]] = {}
    for workshop_id, entry in database.items():
        wid = str(workshop_id).strip()
        if wid.isdigit() and isinstance(entry, dict):
            package_id = str(entry.get("packageId", entry.get("packageid", ""))).strip().casefold()
            if package_id:
                result[wid] = {**entry, "packageId": package_id}
    return result


def resolve_workshop_ids(package_ids: list[str], database: dict[str, dict[str, Any]]) -> tuple[dict[str, str], list[dict[str, str]]]:
    by_package: dict[str, list[str]] = {}
    for workshop_id, entry in database.items():
        package_id = str(entry.get("packageId", "")).casefold()
        if package_id:
            by_package.setdefault(package_id, []).append(str(workshop_id))
    resolved: dict[str, str] = {}
    findings: list[dict[str, str]] = []
    for package_id in package_ids:
        candidates = sorted(set(by_package.get(package_id.casefold(), [])))
        if len(candidates) == 1:
            resolved[package_id] = candidates[0]
        elif not candidates:
            findings.append({"packageId": package_id, "status": "unmapped",
                             "message": "No Workshop Published File ID was found in the supplied Steam database."})
        else:
            findings.append({"packageId": package_id, "status": "ambiguous",
                             "message": "Multiple Workshop IDs map to this package ID: " + ", ".join(candidates)})
    return resolved, findings


def _find_about(item_dir: Path) -> Path | None:
    if not item_dir.is_dir():
        return None
    for child in sorted(item_dir.iterdir(), key=lambda p: p.name.casefold()):
        if child.is_dir() and child.name.casefold() == "about":
            for candidate in child.iterdir():
                if candidate.is_file() and candidate.name.casefold() == "about.xml":
                    return candidate
    return None


def _package_id(about_path: Path) -> str:
    try:
        root = ET.parse(about_path).getroot()
    except (OSError, ET.ParseError) as exc:
        raise WorkshopIngestionError(f"Cannot parse {about_path}: {exc}") from exc
    for child in root:
        if child.tag.casefold() == "packageid":
            return (child.text or "").strip().casefold()
    raise WorkshopIngestionError(f"{about_path} does not declare packageId.")


def _content_hash(item_dir: Path) -> str:
    digest = hashlib.sha256()
    files = sorted((p for p in item_dir.rglob("*") if p.is_file()), key=lambda p: p.relative_to(item_dir).as_posix())
    for path in files:
        relative = path.relative_to(item_dir).as_posix().encode("utf-8")
        digest.update(len(relative).to_bytes(4, "big"))
        digest.update(relative)
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
    return digest.hexdigest()


def _steamcmd_executable(value: str | Path | None) -> str:
    candidate = str(value) if value else (shutil.which("steamcmd") or "")
    if not candidate:
        raise WorkshopIngestionError("SteamCMD not found. Install it or pass --steamcmd.")
    return candidate


def ingest_profile(
    profile_path: str | Path,
    steam_db_path: str | Path,
    workshop_root: str | Path,
    *,
    steamcmd: str | Path | None = None,
    timeout_seconds: int = 900,
    retries: int = 2,
    runner: Callable[..., Any] = subprocess.run,
) -> dict[str, Any]:
    """Download public active Workshop items and produce a provenance manifest."""
    profile = Path(profile_path)
    try:
        root = ET.parse(profile).getroot()
    except (OSError, ET.ParseError) as exc:
        raise WorkshopIngestionError(f"Cannot read profile {profile}: {exc}") from exc
    if root.tag != "ModsConfigData":
        raise WorkshopIngestionError("Expected ModsConfigData root in profile.")
    active = next((x for x in root if x.tag.casefold() == "activemods"), None)
    package_ids = [(x.text or "").strip().casefold() for x in (active if active is not None else []) if x.tag.casefold() == "li"]
    package_ids = [x for x in package_ids if x]
    if not package_ids:
        raise WorkshopIngestionError("Profile contains no active package IDs.")
    database = load_steam_database(steam_db_path)
    # Official Ludeon packages are shipped with the game/DLC, not Workshop items.
    workshop_packages = [pid for pid in package_ids if not pid.startswith("ludeon.rimworld")]
    resolved, resolution_findings = resolve_workshop_ids(workshop_packages, database)
    executable = _steamcmd_executable(steamcmd)
    root_dir = Path(workshop_root).resolve()
    content_root = root_dir / "steamapps" / "workshop" / "content" / APP_ID
    content_root.mkdir(parents=True, exist_ok=True)

    items: list[dict[str, Any]] = []
    for package_id in package_ids:
        if package_id.startswith("ludeon.rimworld"):
            items.append({"packageId": package_id, "status": "base-game", "downloaded": False})
            continue
        workshop_id = resolved.get(package_id)
        if not workshop_id:
            issue = next((x for x in resolution_findings if x["packageId"] == package_id), {})
            items.append({"packageId": package_id, "status": issue.get("status", "unmapped"),
                          "error": issue.get("message", "No Workshop mapping.")})
            continue
        item_dir = content_root / workshop_id
        # Never accept a stale folder left by an earlier failed or partial attempt.
        if item_dir.exists():
            shutil.rmtree(item_dir)
        command = [
            executable, "+force_install_dir", str(root_dir), "+login", "anonymous",
            "+workshop_download_item", APP_ID, workshop_id, "validate", "+quit",
        ]
        last_error = ""
        downloaded = False
        for attempt in range(max(0, retries) + 1):
            try:
                completed = runner(command, check=False, capture_output=True, text=True,
                                   timeout=timeout_seconds, cwd=str(root_dir))
                if completed.returncode == 0 and item_dir.is_dir():
                    downloaded = True
                    break
                last_error = (getattr(completed, "stderr", "") or getattr(completed, "stdout", "") or
                              f"SteamCMD exited with status {completed.returncode}")[-4000:]
            except (OSError, subprocess.TimeoutExpired) as exc:
                last_error = str(exc)
            if attempt < retries:
                time.sleep(min(2 ** attempt, 8))
        record: dict[str, Any] = {
            "packageId": package_id, "workshopId": workshop_id,
            "downloaded": downloaded, "path": str(item_dir),
            "attempts": min(max(0, retries) + 1, attempt + 1),
        }
        if not downloaded:
            record.update(status="download-failed", error=last_error)
            items.append(record)
            continue
        about = _find_about(item_dir)
        if about is None:
            record.update(status="missing-about-xml", error="Downloaded item has no About/About.xml.")
            items.append(record)
            continue
        try:
            actual_package_id = _package_id(about)
        except WorkshopIngestionError as exc:
            record.update(status="invalid-about-xml", error=str(exc))
            items.append(record)
            continue
        record["actualPackageId"] = actual_package_id
        record["aboutXml"] = str(about)
        record["contentSha256"] = _content_hash(item_dir)
        published_file_id = item_dir / "About" / "PublishedFileId.txt"
        if published_file_id.is_file():
            recorded_id = published_file_id.read_text(encoding="utf-8", errors="replace").strip()
            record["aboutPublishedFileId"] = recorded_id
            if recorded_id and recorded_id != workshop_id:
                record.update(status="workshop-id-mismatch",
                              error=f"About/PublishedFileId.txt declares {recorded_id}, expected {workshop_id}.")
                items.append(record)
                continue
        if actual_package_id != package_id:
            record.update(status="package-id-mismatch",
                          error=f"Expected {package_id}, downloaded item declares {actual_package_id}.")
        else:
            record["status"] = "verified"
        items.append(record)

    return {
        "schemaVersion": 1,
        "appId": APP_ID,
        "profile": str(profile.resolve()),
        "steamDatabase": str(Path(steam_db_path).resolve()),
        "steamDatabaseSha256": hashlib.sha256(Path(steam_db_path).read_bytes()).hexdigest(),
        "workshopRoot": str(root_dir),
        "anonymousLogin": True,
        "activePackageCount": len(package_ids),
        "resolvedPackageCount": len(resolved),
        "verifiedCount": sum(x.get("status") == "verified" for x in items),
        "items": items,
        "resolutionFindings": resolution_findings,
        "complete": len(items) == len(package_ids) and all(x.get("status") in {"verified", "base-game"} for x in items),
    }


def write_ingestion_manifest(report: dict[str, Any], output: str | Path) -> None:
    target = Path(output)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(target.suffix + ".tmp")
    temporary.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    temporary.replace(target)
