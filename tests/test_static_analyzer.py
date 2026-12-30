from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from rimworld_validator.static_analyzer import analyze_profile, parse_about_xml, scan_mods


class StaticAnalyzerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.profile = self.root / "ModsConfig.xml"
        self.mods = self.root / "mods"
        self.mods.mkdir()
        self._write_profile(["ludeon.rimworld", "example.framework.alt", "example.beta", "example.alpha"])
        self._write_mod("example.alpha", """<ModMetaData>
          <name>Alpha</name><packageId>example.alpha</packageId>
          <supportedVersions><li>1.6</li></supportedVersions>
          <loadAfter><li>example.beta</li></loadAfter>
          <modDependencies><li><packageId>example.framework</packageId>
            <alternativePackageIds><li>example.framework.alt</li></alternativePackageIds>
          </li></modDependencies>
        </ModMetaData>""")
        self._write_mod("example.beta", """<ModMetaData>
          <name>Beta</name><packageId>example.beta</packageId>
          <loadBefore><li>example.gamma</li></loadBefore>
        </ModMetaData>""")
        self._write_mod("example.gamma", """<ModMetaData>
          <name>Gamma</name><packageId>example.gamma</packageId>
          <forceLoadAfter><li>example.beta</li></forceLoadAfter>
        </ModMetaData>""")
        self._write_mod("example.framework.alt", """<ModMetaData>
          <name>Framework alternate</name><packageId>example.framework.alt</packageId>
        </ModMetaData>""")

    def tearDown(self):
        self.temp.cleanup()

    def _write_profile(self, ids):
        lines = "".join(f"<li>{pid}</li>" for pid in ids)
        self.profile.write_text(
            f"<ModsConfigData><version>1.6.4850 rev645</version><activeMods>{lines}</activeMods></ModsConfigData>",
            encoding="utf-8",
        )

    def _write_mod(self, folder, xml):
        about = self.mods / folder / "About"
        about.mkdir(parents=True, exist_ok=True)
        (about / "About.xml").write_text(xml, encoding="utf-8")

    def _write_json(self, name, value):
        path = self.root / name
        path.write_text(json.dumps(value), encoding="utf-8")
        return path

    def test_scans_about_xml_and_selects_alternative_dependency_provider(self):
        infos, duplicates, warnings = scan_mods([self.mods], "1.6.4850")
        self.assertEqual(set(infos), {
            "example.alpha", "example.beta", "example.gamma", "example.framework.alt"
        })
        self.assertEqual(duplicates, {})
        self.assertEqual(warnings, [])
        dep = infos["example.alpha"].dependencies[0]
        self.assertEqual(dep.package_id, "example.framework")
        self.assertEqual(dep.alternatives, ("example.framework.alt",))

    def test_about_metadata_and_version_specific_sections(self):
        file = self.root / "About.xml"
        file.write_text("""<ModMetaData>
          <name>Versioned</name><packageId>example.versioned</packageId>
          <loadAfter><li>example.base</li></loadAfter>
          <loadAfterByVersion><v1.6><li>example.six</li></v1.6><v1.5><li>example.five</li></v1.5></loadAfterByVersion>
          <forceLoadAfter><li>example.forced</li></forceLoadAfter>
        </ModMetaData>""", encoding="utf-8")
        info = parse_about_xml(file, "1.6.4850")
        self.assertEqual(info.load_after, ["example.six", "example.forced"])

    def test_dependency_order_and_alternative_provider(self):
        report = analyze_profile(self.profile, [self.mods], use_bundled_community_rules=False)
        order = report["sortedMods"]
        self.assertLess(order.index("example.framework.alt"), order.index("example.alpha"))
        self.assertFalse(any(f["category"] == "missing-dependency" for f in report["findings"]))

    def test_missing_dependency_is_an_error_finding(self):
        self._write_profile(["ludeon.rimworld", "example.alpha"])
        report = analyze_profile(self.profile, [self.mods], use_bundled_community_rules=False)
        missing = [f for f in report["findings"] if f["category"] == "missing-dependency"]
        self.assertEqual(len(missing), 1)
        self.assertEqual(missing[0]["severity"], "error")

    def test_community_rule_beats_about_rule_and_reports_rejected_cycle_edge(self):
        community = self._write_json("community.json", {
            "timestamp": 123,
            "rules": {
                "example.beta": {
                    "loadAfter": {"example.alpha": {"value": True, "comment": "curated order"}}
                }
            }
        })
        report = analyze_profile(self.profile, [self.mods], community_rules_path=community)
        self.assertEqual(report["communityRulesTimestamp"], 123)
        self.assertLess(report["sortedMods"].index("example.alpha"), report["sortedMods"].index("example.beta"))
        rejected = report["rejectedOrderingRules"]
        self.assertEqual(len(rejected), 1)
        self.assertEqual(rejected[0]["source"], "about")
        self.assertEqual(rejected[0]["cyclePath"][0], "example.beta")
        self.assertEqual(rejected[0]["cyclePath"][-1], "example.beta")

    def test_manual_order_can_resolve_a_cycle_without_removing_mod(self):
        community = self._write_json("community.json", {
            "rules": {"example.beta": {"loadAfter": {"example.alpha": True}}}
        })
        user = self._write_json("userRules.json", {"rules": {}, "manualOrder": [
            "example.beta", "example.alpha"
        ]})
        report = analyze_profile(self.profile, [self.mods], community_rules_path=community, user_rules_path=user)
        self.assertIn("example.alpha", report["sortedMods"])
        self.assertIn("example.beta", report["sortedMods"])
        self.assertLess(report["sortedMods"].index("example.beta"), report["sortedMods"].index("example.alpha"))
        self.assertTrue(any(r["source"] == "manual" for r in report["acceptedOrderingRules"]))
        self.assertTrue(any(r["source"] == "community" for r in report["rejectedOrderingRules"]))

    def test_ignore_rules_suppress_a_specific_stale_edge(self):
        community = self._write_json("community.json", {
            "rules": {"example.beta": {"loadAfter": {"example.alpha": True}}}
        })
        user = self._write_json("userRules.json", {
            "rules": {}, "ignoreRules": [{
                "source": "community", "before": "example.alpha", "after": "example.beta"
            }]
        })
        report = analyze_profile(self.profile, [self.mods], community_rules_path=community, user_rules_path=user)
        self.assertEqual(report["rejectedOrderingRules"], [])
        self.assertLess(report["sortedMods"].index("example.beta"), report["sortedMods"].index("example.alpha"))

    def test_rimpy_mode_is_deterministic_and_preserves_all_accepted_edges(self):
        first = analyze_profile(self.profile, [self.mods], algorithm="rimpy", use_bundled_community_rules=False)
        second = analyze_profile(self.profile, [self.mods], algorithm="rimpy", use_bundled_community_rules=False)
        self.assertEqual(first["sortedMods"], second["sortedMods"])
        positions = {pid:i for i,pid in enumerate(first["sortedMods"])}
        for rule in first["acceptedOrderingRules"]:
            self.assertLess(positions[rule["before"]], positions[rule["after"]])

    def test_declared_incompatibility_is_reported_as_warning_not_crash_proof(self):
        self._write_mod("example.beta", """<ModMetaData>
          <name>Beta</name><packageId>example.beta</packageId>
          <incompatibleWith><li>example.alpha</li></incompatibleWith>
        </ModMetaData>""")
        report = analyze_profile(self.profile, [self.mods], use_bundled_community_rules=False)
        declared = [f for f in report["findings"] if f["category"] == "declared-incompatibility"]
        self.assertEqual(len(declared), 1)
        self.assertEqual(declared[0]["severity"], "warning")

    def test_duplicate_active_package_id_is_reported(self):
        self._write_profile(["ludeon.rimworld", "example.alpha", "example.alpha"])
        report = analyze_profile(self.profile, [self.mods], use_bundled_community_rules=False)
        self.assertEqual(report["duplicateActivePackageIds"], ["example.alpha"])

    def test_tier_preferences_never_violate_hard_ordering_edges(self):
        user = self._write_json("userRules.json", {
            "rules": {"example.alpha": {"loadAfter": {"ludeon.rimworld": True}}}
        })
        report = analyze_profile(self.profile, [self.mods], user_rules_path=user, use_bundled_community_rules=False)
        positions = {pid:i for i,pid in enumerate(report["sortedMods"])}
        self.assertLess(positions["ludeon.rimworld"], positions["example.alpha"])


    def test_steam_required_items_are_resolved_by_workshop_database_key(self):
        workshop_mod = self.mods / "1234567890" / "About"
        workshop_mod.mkdir(parents=True)
        (workshop_mod / "About.xml").write_text(
            "<ModMetaData><name>Subscriber</name><packageId>example.subscriber</packageId></ModMetaData>",
            encoding="utf-8",
        )
        self._write_profile(["ludeon.rimworld", "example.subscriber"])
        steam_db = self._write_json("steamDB.json", {
            "version": 1,
            "database": {
                "1234567890": {
                    "packageId": "example.subscriber",
                    "dependencies": {"9876543210": {"name": "Required framework", "url": "https://example.invalid"}}
                },
                "9876543210": {"packageId": "example.required.framework"}
            }
        })
        report = analyze_profile(
            self.profile, [self.mods], steam_db_path=steam_db, use_bundled_community_rules=False
        )
        findings = [f for f in report["findings"] if f["category"] == "steam-required-item-missing"]
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["mods"], ["example.subscriber", "example.required.framework"])



if __name__ == "__main__":
    unittest.main()
