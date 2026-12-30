"""Import a RimWorld ModsConfig.xml without modifying it."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path


class ProfileImportError(ValueError):
    """Raised when a ModsConfig.xml file cannot be interpreted safely."""


@dataclass(frozen=True)
class ProfileSnapshot:
    game_version: str
    active_mods: tuple[str, ...]
    known_expansions: tuple[str, ...]

    @property
    def duplicate_package_ids(self) -> tuple[str, ...]:
        seen: set[str] = set()
        duplicates: set[str] = set()
        for package_id in self.active_mods:
            if package_id in seen:
                duplicates.add(package_id)
            seen.add(package_id)
        return tuple(sorted(duplicates))

    def to_dict(self) -> dict[str, object]:
        return {
            "schemaVersion": 1,
            "gameVersion": self.game_version,
            "activeModCount": len(self.active_mods),
            "uniqueActiveModCount": len(set(self.active_mods)),
            "duplicatePackageIds": list(self.duplicate_package_ids),
            "sourceLoadOrder": list(self.active_mods),
            "knownExpansions": list(self.known_expansions),
            "note": (
                "Imported source profile only. This is not a compatibility result and "
                "does not establish that the profile launches successfully."
            ),
        }


def import_mods_config(path: str | Path) -> ProfileSnapshot:
    source = Path(path)
    try:
        root = ET.parse(source).getroot()
    except OSError as exc:
        raise ProfileImportError(f"Cannot read ModsConfig.xml '{source}': {exc}") from exc
    except ET.ParseError as exc:
        raise ProfileImportError(f"Malformed ModsConfig.xml '{source}': {exc}") from exc

    if root.tag != "ModsConfigData":
        raise ProfileImportError(
            f"Expected root element 'ModsConfigData'; found '{root.tag}'."
        )

    version_node = root.find("version")
    if version_node is None or not (version_node.text or "").strip():
        raise ProfileImportError("ModsConfig.xml is missing a non-empty <version> element.")

    active_node = root.find("activeMods")
    if active_node is None:
        raise ProfileImportError("ModsConfig.xml is missing <activeMods>.")
    active_mods = _read_li_values(active_node, "activeMods")
    if not active_mods:
        raise ProfileImportError("<activeMods> contains no package IDs.")

    expansions_node = root.find("knownExpansions")
    expansions = _read_li_values(expansions_node, "knownExpansions") if expansions_node is not None else []

    return ProfileSnapshot(
        game_version=(version_node.text or "").strip(),
        active_mods=tuple(active_mods),
        known_expansions=tuple(expansions),
    )


def _read_li_values(parent: ET.Element, field: str) -> list[str]:
    values: list[str] = []
    for index, node in enumerate(parent.findall("li")):
        value = (node.text or "").strip()
        if not value:
            raise ProfileImportError(f"<{field}> contains an empty <li> at index {index}.")
        values.append(value)
    return values
