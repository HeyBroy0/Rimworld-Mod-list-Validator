"""RimWorld mod-list validation and analysis primitives."""

from .manifest import ManifestError, load_manifest, parse_manifest
from .profile import ProfileImportError, ProfileSnapshot, import_mods_config
from .resolver import ModResolver, ResolutionError
from .static_analyzer import analyze_profile, parse_about_xml, scan_mods, update_community_rules

__all__ = [
    "ManifestError",
    "ModResolver",
    "ProfileImportError",
    "ProfileSnapshot",
    "ResolutionError",
    "analyze_profile",
    "import_mods_config",
    "load_manifest",
    "parse_about_xml",
    "parse_manifest",
    "scan_mods",
    "update_community_rules",
]
