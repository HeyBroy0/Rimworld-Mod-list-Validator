from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from scripts.run_validation_pack import choose_retry_candidate, run_pack


class RetryPolicyTests(unittest.TestCase):
    def test_selects_one_explicit_unrequired_leaf_candidate(self):
        mods = [
            {"packageId": "ludeon.rimworld", "protected": True},
            {"packageId": "fixture.framework"},
            {"packageId": "fixture.ui.patch", "dependencies": ["fixture.framework"]},
        ]
        candidate, reason = choose_retry_candidate(
            ["fixture.ui.patch"], mods, [mod["packageId"] for mod in mods]
        )
        self.assertEqual(candidate, "fixture.ui.patch")
        self.assertIn("single-exact-diagnostic-reference", reason)

    def test_never_removes_core_or_required_provider(self):
        mods = [
            {"packageId": "ludeon.rimworld", "protected": True},
            {"packageId": "fixture.framework"},
            {"packageId": "fixture.consumer", "dependencies": ["fixture.framework"]},
        ]
        active = [mod["packageId"] for mod in mods]
        core, _ = choose_retry_candidate(["ludeon.rimworld"], mods, active)
        provider, reason = choose_retry_candidate(["fixture.framework"], mods, active)
        self.assertIsNone(core)
        self.assertIsNone(provider)
        self.assertIn("required-by-active-package", reason)

    def test_ambiguous_evidence_requires_human_review(self):
        mods = [
            {"packageId": "ludeon.rimworld"},
            {"packageId": "fixture.one"},
            {"packageId": "fixture.two"},
        ]
        candidate, reason = choose_retry_candidate(
            ["fixture.one", "fixture.two"], mods, [mod["packageId"] for mod in mods]
        )
        self.assertIsNone(candidate)
        self.assertIn("ambiguous-diagnostic-evidence", reason)

    def test_retry_is_recorded_and_original_profile_is_preserved(self):
        pack = {
            "id": "test-recovery",
            "mods": [
                {"packageId": "ludeon.rimworld", "protected": True},
                {"packageId": "fixture.framework"},
                {"packageId": "fixture.leaf", "dependencies": ["fixture.framework"]},
            ],
            "startupSimulation": {"initialStatus": "load_error"},
            "retrySteps": [{
                "reportedPackageIds": ["fixture.leaf"],
                "resultAfterRemoval": "success",
            }],
            "expectedResult": "recovered_failure",
        }
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary)
            report = run_pack(pack, output, "1.6.4850 rev645")
            original = (output / "ModsConfig.original.xml").read_text(encoding="utf-8")
            used = (output / "profile-used.xml").read_text(encoding="utf-8")
            self.assertIn("fixture.leaf", original)
            self.assertNotIn("fixture.leaf", used)
            self.assertEqual(report["validationResult"], "recovered_failure")
            self.assertFalse(report["runtimeExecutionPerformed"])
            self.assertTrue((output / "content-hashes.json").is_file())
            self.assertTrue((output / "retry-history.json").is_file())


if __name__ == "__main__":
    unittest.main()
