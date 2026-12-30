"""RimWorld mod-list validation and analysis primitives."""

from .manifest import ManifestError, load_manifest, parse_manifest
from .profile import ProfileImportError, ProfileSnapshot, import_mods_config
from .resolver import ModResolver, ResolutionError
from .static_analyzer import analyze_profile, parse_about_xml, scan_mods, update_community_rules
from .workshop import WorkshopIngestionError, ingest_profile, load_steam_database, resolve_workshop_ids

__all__ = [
    "ManifestError",
    "ModResolver",
    "ProfileImportError",
    "ProfileSnapshot",
    "ResolutionError",
    "WorkshopIngestionError",
    "analyze_profile",
    "import_mods_config",
    "ingest_profile",
    "load_manifest",
    "load_steam_database",
    "parse_about_xml",
    "parse_manifest",
    "resolve_workshop_ids",
    "scan_mods",
    "update_community_rules",
]
