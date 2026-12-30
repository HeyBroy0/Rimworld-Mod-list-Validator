"""RimSort-compatible static profile analysis with deterministic cycle-aware sorting."""
from __future__ import annotations

import json
import re
import urllib.request
import xml.etree.ElementTree as ET
from collections import defaultdict, deque
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

SOURCE_PRIORITY = {"manual": 500, "user": 400, "community": 300, "about": 200,
                   "dependency": 100, "steam": 90}
TIER_ZERO = {
    "ludeon.rimworld", "ludeon.rimworld.royalty", "ludeon.rimworld.ideology",
    "ludeon.rimworld.biotech", "ludeon.rimworld.anomaly", "ludeon.rimworld.odyssey",
    "zetrith.prepatcher", "brrainz.harmony", "brrainz.visualexceptions",
}
TIER_ONE = {
    "adaptive.storage.framework",
    "aoba.framework",
    "aoba.exosuit.framework",
    "ebsg.framework",
    "imranfish.xmlextensions",
    "thesepeople.ritualattachableoutcomes",
    "ohno.asf.ab.local",
    "oskarpotocki.vanillafactionsexpanded.core",
    "owlchemist.cherrypicker",
    "redmattis.betterprerequisites",
    "smashphil.vehicleframework",
    "unlimitedhugs.hugslib",
    "vanillaexpanded.backgrounds",
}


@dataclass(frozen=True)
class Dependency:
    package_id: str
    alternatives: tuple[str, ...] = ()
    may_require: tuple[str, ...] = ()
    may_require_any: tuple[str, ...] = ()
    may_require_all: tuple[str, ...] = ()
    label: str = ""


@dataclass
class ModInfo:
    package_id: str
    name: str
    path: str
    workshop_id: str | None = None
    mod_version: str = ""
    supported_versions: tuple[str, ...] = ()
    dependencies: list[Dependency] = field(default_factory=list)
    load_after: list[str] = field(default_factory=list)
    load_before: list[str] = field(default_factory=list)
    incompatible_with: list[str] = field(default_factory=list)
    load_top: bool = False
    load_bottom: bool = False
    warnings: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class OrderRule:
    before: str
    after: str
    source: str
    priority: int
    reason: str


@dataclass
class RejectedRule:
    before: str
    after: str
    source: str
    priority: int
    reason: str
    cycle_path: list[str]

    def to_dict(self) -> dict[str, Any]:
        return {
            "before": self.before,
            "after": self.after,
            "source": self.source,
            "priority": self.priority,
            "reason": self.reason,
            "cyclePath": list(self.cycle_path),
        }


@dataclass
class Finding:
    severity: str
    category: str
    mods: list[str]
    message: str
    source: str = ""


def _children(node: ET.Element, name: str) -> list[ET.Element]:
    return [child for child in list(node) if child.tag.casefold() == name.casefold()]


def _child(node: ET.Element, name: str) -> ET.Element | None:
    return next(iter(_children(node, name)), None)


def _li(node: ET.Element | None) -> list[str]:
    if node is None:
        return []
    values = [((x.text or "").strip()) for x in _children(node, "li")]
    if not values and (node.text or "").strip():
        values = [node.text.strip()]
    return list(dict.fromkeys(x.casefold() for x in values if x))


def _li_preserve(node: ET.Element | None) -> list[str]:
    if node is None:
        return []
    values = [((x.text or "").strip().casefold()) for x in _children(node, "li")]
    if not values and (node.text or "").strip():
        values = [node.text.strip().casefold()]
    return [value for value in values if value]


def _version_section(root: ET.Element, base: str, game_version: str) -> ET.Element | None:
    major_minor = re.match(r"\s*v?(\d+)\.(\d+)", game_version)
    if not major_minor:
        return _child(root, base)
    key = f"v{major_minor.group(1)}.{major_minor.group(2)}"
    version_container = _child(root, base + "ByVersion")
    if version_container is not None:
        for item in list(version_container):
            if item.tag.casefold() == key.casefold():
                return item
    return _child(root, base)


def parse_about_xml(path: str | Path, game_version: str) -> ModInfo:
    file = Path(path)
    try:
        root = ET.parse(file).getroot()
    except (OSError, ET.ParseError) as exc:
        raise ValueError(f"Cannot parse {file}: {exc}") from exc
    package_id = (_child(root, "packageId").text or "").strip().casefold() if _child(root, "packageId") is not None else ""
    if not package_id:
        raise ValueError(f"{file} is missing packageId")
    name = (_child(root, "name").text or "").strip() if _child(root, "name") is not None else package_id
    path_folder = file.parent.parent
    workshop_id = path_folder.name if path_folder.name.isdigit() else None

    dependencies: list[Dependency] = []
    deps_root = _version_section(root, "modDependencies", game_version)
    for item in _children(deps_root, "li") if deps_root is not None else []:
        dep_id = (_child(item, "packageId").text or "").strip().casefold() if _child(item, "packageId") is not None else ((item.text or "").strip().casefold())
        if not dep_id:
            continue
        alternatives = _li(_child(item, "alternativePackageIds"))
        split_attr = lambda key: tuple(x.casefold() for x in re.split(r"[,;\s]+", item.attrib.get(key, "").strip()) if x)
        dependencies.append(Dependency(
            dep_id, tuple(alternatives), split_attr("MayRequire"),
            split_attr("MayRequireAnyOf"), split_attr("MayRequireAllOf"),
            (_child(item, "displayName").text or "").strip() if _child(item, "displayName") is not None else dep_id,
        ))

    after = _li(_version_section(root, "loadAfter", game_version))
    before = _li(_version_section(root, "loadBefore", game_version))
    after += _li(_child(root, "forceLoadAfter"))
    before += _li(_child(root, "forceLoadBefore"))
    incompatible = _li(_version_section(root, "incompatibleWith", game_version))
    versions = tuple(re.sub(r"^v", "", x, flags=re.I) for x in _li(_child(root, "supportedVersions")))
    return ModInfo(
        package_id, name, str(path_folder), workshop_id,
        (_child(root, "modVersion").text or "").strip() if _child(root, "modVersion") is not None else "",
        versions, dependencies, list(dict.fromkeys(after)), list(dict.fromkeys(before)),
        incompatible, bool(_child(root, "loadTop") is not None),
        bool(_child(root, "loadBottom") is not None),
    )


def scan_mods(roots: list[str | Path], game_version: str) -> tuple[dict[str, ModInfo], dict[str, list[str]], list[str]]:
    found: dict[str, ModInfo] = {}
    duplicates: dict[str, list[str]] = {}
    warnings: list[str] = []
    for root_value in roots:
        root = Path(root_value)
        if not root.is_dir():
            warnings.append(f"Mods directory does not exist: {root}")
            continue
        try:
            folders = sorted((p for p in root.iterdir() if p.is_dir()), key=lambda p: p.name.casefold())
        except OSError as exc:
            warnings.append(f"Cannot scan {root}: {exc}")
            continue
        try:
            root_is_mod = any(p.name.casefold() == "about" for p in root.iterdir() if p.is_dir())
        except OSError as exc:
            warnings.append(f"Cannot inspect mod root {root}: {exc}")
            continue
        candidates = [root] if root_is_mod else []
        candidates.extend(folders)
        for folder in candidates:
            about = next((p / "About.xml" for p in sorted(folder.iterdir(), key=lambda p:p.name.casefold())
                          if p.is_dir() and p.name.casefold() == "about" and (p / "About.xml").is_file()), None)
            if about is None and folder == root:
                about = next((p for p in folder.iterdir() if p.is_file() and p.name.casefold() == "about.xml"), None)
            if about is None:
                continue
            try:
                info = parse_about_xml(about, game_version)
            except ValueError as exc:
                warnings.append(str(exc))
                continue
            if info.package_id in found:
                duplicates.setdefault(info.package_id, [found[info.package_id].path]).append(info.path)
            else:
                found[info.package_id] = info
    return found, duplicates, warnings


def _rule_map(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        return {}
    rules = raw.get("rules", raw)
    return rules if isinstance(rules, dict) else {}


def _entry_map(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    return {}


def load_rule_file(path: str | Path) -> tuple[dict[str, dict[str, Any]], int]:
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Cannot read rules file {path}: {exc}") from exc
    rules = _rule_map(raw)
    normalized = {str(pid).casefold(): _entry_map(entry) for pid, entry in rules.items() if isinstance(entry, dict)}
    return normalized, int(raw.get("timestamp", 0) or 0) if isinstance(raw, dict) else 0


def load_steam_db(path: str | Path) -> dict[str, Any]:
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Cannot read Steam database {path}: {exc}") from exc
    db = raw.get("database", {}) if isinstance(raw, dict) else {}
    return {str(k): v for k, v in db.items()} if isinstance(db, dict) else {}


def _mapping_keys(value: Any) -> list[str]:
    if isinstance(value, dict):
        return [str(k).casefold() for k in value]
    if isinstance(value, list):
        return [str(x).casefold() for x in value]
    return []


def _rule_truth(value: Any) -> bool:
    return value is True or (isinstance(value, dict) and value.get("value") is True)


def _rule_comment(value: Any) -> str:
    if not isinstance(value, dict):
        return ""
    comment = value.get("comment", "")
    if isinstance(comment, list):
        return "; ".join(str(item) for item in comment if item)
    return str(comment or "")


def _find_path(graph: dict[str, set[str]], start: str, goal: str) -> list[str] | None:
    queue = deque([start])
    parent: dict[str, str | None] = {start: None}
    while queue:
        current = queue.popleft()
        if current == goal:
            path = [goal]
            while parent[path[-1]] is not None:
                path.append(parent[path[-1]])  # type: ignore[arg-type]
            return list(reversed(path))
        for nxt in sorted(graph.get(current, ())):
            if nxt not in parent:
                parent[nxt] = current
                queue.append(nxt)
    return None


def _accept_rules(mods: set[str], rules: list[OrderRule], original: list[str]) -> tuple[dict[str,set[str]], list[OrderRule], list[RejectedRule]]:
    position = {pid:i for i,pid in enumerate(original)}
    applicable = [r for r in rules if r.before in mods and r.after in mods and r.before != r.after]
    # Higher-trust sources first; ties retain rules that agree with the submitted order.
    applicable.sort(key=lambda r:(-r.priority, 0 if position.get(r.before,0) < position.get(r.after,0) else 1,
                                 r.source.casefold(), r.before, r.after))
    graph: dict[str,set[str]] = {pid:set() for pid in mods}
    accepted: list[OrderRule] = []
    rejected: list[RejectedRule] = []
    seen: set[tuple[str,str,str]] = set()
    for rule in applicable:
        key = (rule.before, rule.after, rule.source)
        if key in seen:
            continue
        seen.add(key)
        path = _find_path(graph, rule.after, rule.before)
        if path:
            rejected.append(RejectedRule(rule.before, rule.after, rule.source, rule.priority, rule.reason,
                                          [rule.before, *path]))
            continue
        graph[rule.before].add(rule.after)
        accepted.append(rule)
    return graph, accepted, rejected


def _assign_tiers(mods: set[str], infos: dict[str, ModInfo], rules: dict[str, dict[str, Any]]) -> dict[str,int]:
    prereqs = {pid:set() for pid in mods}
    dependents = {pid:set() for pid in mods}
    for pid, info in infos.items():
        if pid not in mods:
            continue
        for dep in info.dependencies:
            if dep.may_require and not any(x in mods for x in dep.may_require):
                continue
            if dep.may_require_any and not any(x in mods for x in dep.may_require_any):
                continue
            if dep.may_require_all and not all(x in mods for x in dep.may_require_all):
                continue
            providers = [dep.package_id, *dep.alternatives]
            selected = next((x for x in providers if x in mods), None)
            if selected:
                prereqs[pid].add(selected)
                dependents[selected].add(pid)
    def closure(seed: set[str], graph: dict[str,set[str]]) -> set[str]:
        seen: set[str] = set()
        stack = list(seed & mods)
        while stack:
            x = stack.pop()
            if x in seen: continue
            seen.add(x)
            stack.extend(graph.get(x, ()))
        return seen
    zero = closure(TIER_ZERO, prereqs)
    top = {pid for pid in mods if _rule_truth(rules.get(pid, {}).get("loadTop"))}
    one = closure(TIER_ONE | top, prereqs) - zero
    bottom = {pid for pid in mods if _rule_truth(rules.get(pid, {}).get("loadBottom"))}
    three = closure(bottom, dependents) - zero - one
    return {pid: 0 if pid in zero else 1 if pid in one else 3 if pid in three else 2 for pid in mods}


def _kahn(mods: set[str], graph: dict[str,set[str]], rank: dict[str,tuple[Any,...]]) -> list[str]:
    import heapq
    indegree = {pid:0 for pid in mods}
    for targets in graph.values():
        for target in targets: indegree[target] += 1
    ready = [(rank[pid],pid) for pid in mods if indegree[pid] == 0]
    heapq.heapify(ready)
    ordered: list[str] = []
    while ready:
        _, pid = heapq.heappop(ready)
        ordered.append(pid)
        for target in sorted(graph[pid]):
            indegree[target] -= 1
            if indegree[target] == 0:
                heapq.heappush(ready,(rank[target],target))
    if len(ordered) != len(mods):
        raise RuntimeError("Internal error: order graph is cyclic after cycle filtering.")
    return ordered


def _bundled_community_rules_path() -> Path:
    source_checkout = Path(__file__).resolve().parents[2] / "databases" / "communityRules.json"
    user_cache = Path.home() / ".cache" / "rimworld-mod-list-validator" / "communityRules.json"
    package_data = Path(__file__).resolve().parent / "data" / "communityRules.json"
    if source_checkout.is_file():
        return source_checkout
    if user_cache.is_file():
        return user_cache
    return package_data


def _default_community_rules_update_path() -> Path:
    source_checkout = Path(__file__).resolve().parents[2] / "databases" / "communityRules.json"
    if source_checkout.is_file():
        return source_checkout
    return Path.home() / ".cache" / "rimworld-mod-list-validator" / "communityRules.json"


def analyze_profile(
    profile_path: str | Path,
    mods_dirs: list[str | Path] | None = None,
    *,
    community_rules_path: str | Path | None = None,
    user_rules_path: str | Path | None = None,
    steam_db_path: str | Path | None = None,
    algorithm: str = "topological",
    infer_dependency_order: bool = True,
    use_bundled_community_rules: bool = True,
) -> dict[str, Any]:
    try:
        root = ET.parse(profile_path).getroot()
    except (OSError, ET.ParseError) as exc:
        raise ValueError(f"Cannot read ModsConfig.xml {profile_path}: {exc}") from exc
    if root.tag != "ModsConfigData":
        raise ValueError("Expected ModsConfigData root in ModsConfig.xml.")
    version_node = _child(root, "version")
    game_version = (version_node.text or "").strip() if version_node is not None else "unknown"
    active_node = _child(root, "activeMods")
    original = _li_preserve(active_node)
    if not original:
        raise ValueError("ModsConfig.xml has an empty activeMods section.")
    mods = set(original)
    findings: list[Finding] = []
    duplicate_active = sorted({pid for pid in original if original.count(pid) > 1})
    if duplicate_active:
        findings.append(Finding("error","duplicate-active-package-id",duplicate_active,
                                "ModsConfig.xml contains duplicate active package IDs.","ModsConfig.xml"))

    infos, duplicate_metadata, scan_warnings = scan_mods(mods_dirs or [], game_version)
    for warning in scan_warnings:
        findings.append(Finding("warning","metadata-scan",[],warning,"filesystem"))
    if mods_dirs:
        missing = sorted(mods - set(infos) - TIER_ZERO)
        for pid in missing:
            findings.append(Finding("warning","missing-about-xml",[pid],
                                    "No About.xml was found in the supplied mod roots.","filesystem"))
    for pid, paths in duplicate_metadata.items():
        if pid in mods:
            findings.append(Finding("warning","duplicate-mod-metadata",[pid],
                                    "Multiple installed folders claim this package ID: " + ", ".join(paths),
                                    "About.xml"))

    community: dict[str,dict[str,Any]] = {}
    timestamp = 0
    if community_rules_path:
        community, timestamp = load_rule_file(community_rules_path)
    elif use_bundled_community_rules:
        bundled = _bundled_community_rules_path()
        if bundled.is_file():
            community, timestamp = load_rule_file(bundled)
    user_rules: dict[str,dict[str,Any]] = {}
    manual_order: list[str] = []
    ignore_rules: list[dict[str,str]] = []
    if user_rules_path:
        user_rules, _ = load_rule_file(user_rules_path)
        raw_user = json.loads(Path(user_rules_path).read_text(encoding="utf-8"))
        manual_order = [str(x).casefold() for x in raw_user.get("manualOrder", [])]
        ignore_rules = raw_user.get("ignoreRules", [])

    steam_db = load_steam_db(steam_db_path) if steam_db_path else {}

    for pid, info in infos.items():
        if pid not in mods: continue
        for dep in info.dependencies:
            conditions = dep.may_require
            if conditions and not any(x in mods for x in conditions): continue
            if dep.may_require_any and not any(x in mods for x in dep.may_require_any): continue
            if dep.may_require_all and not all(x in mods for x in dep.may_require_all): continue
            providers = [dep.package_id, *dep.alternatives]
            if not any(x in mods for x in providers):
                findings.append(Finding("error","missing-dependency",[pid,*providers],
                    f"'{pid}' requires '{dep.label or dep.package_id}' (one of {', '.join(providers)}).","About.xml"))
        for target in info.incompatible_with:
            if target in mods and target != pid:
                findings.append(Finding("warning","declared-incompatibility",[pid,target],
                    "About.xml declares these active mods incompatible; this is a declaration, not independently reproduced runtime evidence.",
                    "About.xml"))
        if info.supported_versions:
            gm = re.match(r"\s*v?(\d+\.\d+)",game_version)
            normalized = {re.sub(r"^v","",v,flags=re.I)[:3] for v in info.supported_versions}
            if gm and gm.group(1) not in normalized:
                findings.append(Finding("warning","game-version-mismatch",[pid],
                    f"Mod declares supportedVersions {', '.join(info.supported_versions)}; profile is {game_version}.","About.xml"))

    tiers = _assign_tiers(mods, infos, {**community, **user_rules})
    rules: list[OrderRule] = []
    ignored = {(str(r.get("source","*")).casefold(),str(r.get("before","")).casefold(),
                str(r.get("after","")).casefold()) for r in ignore_rules if isinstance(r,dict)}
    def add(before: str, after: str, source: str, reason: str, priority: int | None = None) -> None:
        before, after = before.casefold(), after.casefold()
        if before not in mods or after not in mods or before == after: return
        if (source.casefold(),before,after) in ignored or ("*",before,after) in ignored: return
        rules.append(OrderRule(before,after,source,priority if priority is not None else SOURCE_PRIORITY[source],reason))
    for pid, info in infos.items():
        if pid not in mods: continue
        for target in info.load_after: add(target,pid,"about","About.xml loadAfter/forceLoadAfter")
        for target in info.load_before: add(pid,target,"about","About.xml loadBefore/forceLoadBefore")
        if infer_dependency_order and tiers.get(pid, 2) not in (1, 3):
            for dep in info.dependencies:
                if dep.may_require and not any(x in mods for x in dep.may_require):
                    continue
                if dep.may_require_any and not any(x in mods for x in dep.may_require_any):
                    continue
                if dep.may_require_all and not all(x in mods for x in dep.may_require_all):
                    continue
                provider = next((x for x in [dep.package_id, *dep.alternatives]
                                 if x in mods and tiers.get(x, 2) not in (1, 3)), None)
                if provider:
                    add(provider, pid, "dependency", "Inferred prerequisite-before-dependent order")
    for source_name, mapping, priority in (("community",community,SOURCE_PRIORITY["community"]),
                                           ("user",user_rules,SOURCE_PRIORITY["user"])):
        for pid, data in mapping.items():
            if pid not in mods: continue
            load_after_rules = data.get("loadAfter", {})
            for target in _mapping_keys(load_after_rules):
                comment = _rule_comment(load_after_rules.get(target)) if isinstance(load_after_rules, dict) else ""
                add(target, pid, source_name, f"{source_name} loadAfter" + (f": {comment}" if comment else ""))
            load_before_rules = data.get("loadBefore", {})
            for target in _mapping_keys(load_before_rules):
                comment = _rule_comment(load_before_rules.get(target)) if isinstance(load_before_rules, dict) else ""
                add(pid, target, source_name, f"{source_name} loadBefore" + (f": {comment}" if comment else ""))
            incompat_rules = data.get("incompatibleWith", {})
            for target in _mapping_keys(incompat_rules):
                if target in mods and target != pid:
                    comment = _rule_comment(incompat_rules.get(target)) if isinstance(incompat_rules, dict) else ""
                    findings.append(Finding("warning","declared-incompatibility",[pid,target],
                        f"{source_name} database declares these mods incompatible; this is a sourced rule, not reproduced runtime evidence."
                        + (f" Note: {comment}" if comment else ""), source_name))
            # loadTop/loadBottom participate in tier assignment; do not expand them
            # into O(n^2) all-pairs ordering edges.
    # Steam Required items provide useful missing-dependency evidence and low-priority order hints.
    if steam_db:
        for pid, info in infos.items():
            if pid not in mods or not info.workshop_id:
                continue
            # RimSort's Steam DB is keyed by Workshop Published File ID. Each
            # dependency map is keyed by the required item's Published File ID.
            entry = steam_db.get(info.workshop_id, {})
            required = entry.get("dependencies", {}) if isinstance(entry, dict) else {}
            if not isinstance(required, dict):
                continue
            for required_workshop_id in required:
                required_entry = steam_db.get(str(required_workshop_id), {})
                dep_pid = str(required_entry.get("packageId", required_entry.get("dependency_packageid", ""))).casefold() if isinstance(required_entry, dict) else ""
                if not dep_pid:
                    findings.append(Finding(
                        "warning", "steam-required-item-unresolved", [pid, str(required_workshop_id)],
                        "Steam Required item has no packageId in the supplied Steam database.",
                        "SteamDB",
                    ))
                elif dep_pid not in mods:
                    findings.append(Finding(
                        "warning", "steam-required-item-missing", [pid, dep_pid],
                        "Steam Required item is not active; confirm this dependency for the selected game version.",
                        "SteamDB",
                    ))
                else:
                    add(dep_pid, pid, "steam", "Steam Workshop Required item", SOURCE_PRIORITY["steam"])

    for left,right in zip(manual_order,manual_order[1:]):
        add(left,right,"manual","Manual user ordering sequence")
    # User rules may specify a manual chain under rules.manualOrder as a convenience.
    manual_inactive = sorted(set(manual_order)-mods)
    for pid in manual_inactive:
        findings.append(Finding("warning","manual-order-missing-mod",[pid],"Manual order references a package ID not active in this profile.","user rules"))

    graph, accepted, rejected = _accept_rules(mods,rules,original)
    name_by_id = {pid: infos[pid].name for pid in infos}
    pos = {pid:i for i,pid in enumerate(original)}
    if algorithm == "rimpy":
        rank = {pid:(tiers.get(pid,2),name_by_id.get(pid,pid).casefold(),pos.get(pid,10**9),pid) for pid in mods}
    elif algorithm == "topological":
        rank = {pid:(tiers.get(pid,2),pos.get(pid,10**9),name_by_id.get(pid,pid).casefold(),pid) for pid in mods}
    else:
        raise ValueError("algorithm must be 'topological' or 'rimpy'")
    ordered = _kahn(mods,graph,rank)
    for rejected_rule in rejected:
        findings.append(Finding("warning","load-order-cycle-edge-rejected",
            [rejected_rule.before,rejected_rule.after],
            f"Rejected {rejected_rule.source} rule {rejected_rule.before} before {rejected_rule.after}; cycle: {' -> '.join(rejected_rule.cycle_path)}",
            rejected_rule.source))
    for pid in infos:
        if pid in mods:
            for warning in infos[pid].warnings:
                findings.append(Finding("warning","about-xml-warning",[pid],warning,"About.xml"))

    return {
        "schemaVersion":1,"gameVersion":game_version,"algorithm":algorithm,
        "originalModCount":len(original),"sortedModCount":len(ordered),
        "metadataCount":sum(1 for pid in mods if pid in infos),
        "missingMetadata":sorted(mods-set(infos)-TIER_ZERO) if mods_dirs else [],
        "duplicateMetadata":duplicate_metadata,"duplicateActivePackageIds":duplicate_active,
        "originalMods":original,"sortedMods":ordered,"tierByMod":tiers,
        "acceptedOrderingRules":[asdict(x) for x in accepted],
        "rejectedOrderingRules":[x.to_dict() for x in rejected],
        "findings":[asdict(x) for x in findings],
        "communityRulesTimestamp":timestamp,
        "summary":{"errors":sum(f.severity=="error" for f in findings),
                   "warnings":sum(f.severity=="warning" for f in findings),
                   "rejectedOrderEdges":len(rejected)},
        "notes":[
            "Static analysis only: this is not a RimWorld launch or gameplay test.",
            "Ordering tiers are tie-break preferences; a retained explicit ordering edge always wins.",
            "Cycle handling rejects the weakest conflicting edge and records the full cycle path and source.",
            "Use userRules.json ignoreRules plus manualOrder to override a stale rule without removing the mod.",
            "Declared incompatibilities and overlaps are not proof of runtime crashes.",
        ],
    }


def update_community_rules(destination: str | Path | None = None) -> dict[str, Any]:
    """Fetch and atomically replace the bundled CC0 RimSort Community Rules snapshot."""
    target = Path(destination) if destination else _default_community_rules_update_path()
    url = "https://raw.githubusercontent.com/RimSort/Community-Rules-Database/main/communityRules.json"
    request = urllib.request.Request(url, headers={"User-Agent": "RimWorld-Mod-List-Validator"})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            payload = response.read()
        parsed = json.loads(payload.decode("utf-8"))
    except Exception as exc:
        raise ValueError(f"Could not fetch or parse the upstream Community Rules database: {exc}") from exc
    if not isinstance(parsed, dict) or not isinstance(parsed.get("rules"), dict):
        raise ValueError("Upstream response is not a valid Community Rules database.")
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(target.suffix + ".tmp")
    try:
        temporary.write_bytes(payload)
        temporary.replace(target)
    except OSError as exc:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass
        raise ValueError(f"Could not atomically write Community Rules database to {target}: {exc}") from exc
    return {
        "path": str(target),
        "timestamp": int(parsed.get("timestamp", 0) or 0),
        "entries": len(parsed["rules"]),
        "bytes": len(payload),
    }
