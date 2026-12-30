from __future__ import annotations

import json
import unittest
from pathlib import Path

from rimworld_validator.manifest import ManifestError, parse_manifest
from rimworld_validator.resolver import ModResolver, ResolutionError


class ResolverTests(unittest.TestCase):
    def load_example(self):
        path = Path(__file__).parents[1] / "examples" / "alternatives-overrides.json"
        return parse_manifest(json.loads(path.read_text(encoding="utf-8")))

    def test_alternative_group_selects_preferred_option_without_claiming_crash(self):
        report = ModResolver(self.load_example()).resolve()
        selected = set(report.selected_mods)
        self.assertIn("example.visuals.modern", selected)
        self.assertNotIn("example.visuals.legacy", selected)

        excluded = {item.package_id: item for item in report.excluded_mods}
        self.assertEqual(excluded["example.visuals.legacy"].category, "alternative")
        self.assertIn("not a claim that the mods crash together", excluded["example.visuals.legacy"].reason)

    def test_override_keeps_both_and_places_overrider_after_target(self):
        report = ModResolver(self.load_example()).resolve()
        selected = set(report.selected_mods)
        self.assertIn("example.gameplay.overhaul", selected)
        self.assertIn("example.ui.compatpatch", selected)
        self.assertLess(
            report.selected_mods.index("example.gameplay.overhaul"),
            report.selected_mods.index("example.ui.compatpatch"),
        )
        self.assertTrue(any(f.kind == "override-applied" for f in report.findings))

    def test_hard_incompatibility_blocks_lower_priority_candidate(self):
        report = ModResolver(self.load_example()).resolve()
        selected = set(report.selected_mods)
        self.assertIn("example.ai.alpha", selected)
        self.assertNotIn("example.ai.beta", selected)
        excluded = {item.package_id: item for item in report.excluded_mods}
        self.assertEqual(excluded["example.ai.beta"].category, "hard-incompatible")

    def test_dependencies_are_selected_and_loaded_before_dependent(self):
        report = ModResolver(self.load_example()).resolve()
        self.assertIn("example.framework", report.selected_mods)
        self.assertLess(
            report.selected_mods.index("example.framework"),
            report.selected_mods.index("example.gameplay.overhaul"),
        )

    def test_overlap_is_reported_but_does_not_remove_either_mod(self):
        report = ModResolver(self.load_example()).resolve()
        selected = set(report.selected_mods)
        self.assertIn("example.gameplay.overhaul", selected)
        self.assertIn("example.ui.compatpatch", selected)
        overlaps = [f for f in report.findings if f.kind == "content-overlap"]
        self.assertEqual(len(overlaps), 1)
        self.assertIn("does not imply incompatibility", overlaps[0].reason)

    def test_load_order_cycle_is_an_error(self):
        raw = {
            "schemaVersion": 1,
            "gameVersion": "1.6",
            "baseMods": ["ludeon.rimworld"],
            "candidateMods": [
                {"packageId": "example.alpha", "loadAfter": ["example.beta"]},
                {"packageId": "example.beta", "loadAfter": ["example.alpha"]},
            ],
        }
        with self.assertRaisesRegex(ResolutionError, "Load-order cycle"):
            ModResolver(parse_manifest(raw)).resolve()

    def test_required_mod_cannot_be_silently_excluded(self):
        raw = {
            "schemaVersion": 1,
            "gameVersion": "1.6",
            "baseMods": ["ludeon.rimworld"],
            "requiredMods": ["example.a", "example.b"],
            "candidateMods": [
                {"packageId": "example.a"},
                {"packageId": "example.b"},
            ],
            "rules": {
                "hardIncompatible": [
                    {"mods": ["example.a", "example.b"], "reason": "required fixture", "source": "test"}
                ]
            },
        }
        with self.assertRaisesRegex(ResolutionError, "Required mod"):
            ModResolver(parse_manifest(raw)).resolve()

    def test_manifest_rejects_unknown_dependency(self):
        raw = {
            "schemaVersion": 1,
            "gameVersion": "1.6",
            "baseMods": ["ludeon.rimworld"],
            "candidateMods": [{"packageId": "example.a", "requires": ["example.missing"]}],
        }
        with self.assertRaisesRegex(ManifestError, "not in baseMods or candidateMods"):
            parse_manifest(raw)


if __name__ == "__main__":
    unittest.main()
