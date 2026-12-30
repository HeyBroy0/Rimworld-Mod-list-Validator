from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "validation" / "rimworld-1.6-live-modpacks.json"
PREPARE = ROOT / "scripts" / "prepare_live_modpacks.py"
RENDER = ROOT / "scripts" / "render_live_modpack_assertions.py"


class LiveModpackManifestTests(unittest.TestCase):
    def test_seven_profiles_produce_a_valid_matrix(self) -> None:
        result = subprocess.run(
            [sys.executable, str(PREPARE), "--manifest", str(MANIFEST)],
            cwd=ROOT, check=True, capture_output=True, text=True,
        )
        matrix = json.loads(result.stdout)
        self.assertEqual(len(matrix["include"]), 7)
        self.assertEqual(
            {row["name"] for row in matrix["include"]},
            {"baseline", "ui-tools", "worldgen", "plant-food", "ui-production", "world-production", "integrated"},
        )
        self.assertEqual(len({row["index"] for row in matrix["include"]}), 7)

    def test_manifest_preserves_dependency_first_staging_order(self) -> None:
        result = subprocess.run(
            [sys.executable, str(PREPARE), "--manifest", str(MANIFEST)],
            cwd=ROOT, check=True, capture_output=True, text=True,
        )
        matrix = json.loads(result.stdout)
        by_name = {row["name"]: row for row in matrix["include"]}
        self.assertIn("UnlimitedHugs.HugsLib:818773962", by_name["worldgen"]["workshop_mods"])
        self.assertLess(
            by_name["worldgen"]["workshop_mods"].index("UnlimitedHugs.HugsLib"),
            by_name["worldgen"]["workshop_mods"].index("m00nl1ght.MapPreview"),
        )
        self.assertLess(
            by_name["plant-food"]["workshop_mods"].index("OskarPotocki.VanillaFactionsExpanded.Core"),
            by_name["plant-food"]["workshop_mods"].index("VanillaExpanded.VPlantsE"),
        )

    def test_pack_specific_feature_asserts_load_and_dependency_order(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "selected-mods.feature"
            subprocess.run(
                [sys.executable, str(RENDER), "--manifest", str(MANIFEST),
                 "--pack-id", "worldgen", "--output", str(output)],
                cwd=ROOT, check=True,
            )
            content = output.read_text(encoding="utf-8")
        self.assertIn('mod "m00nl1ght.MapPreview" is loaded', content)
        self.assertIn('mod "UnlimitedHugs.HugsLib" loads before "m00nl1ght.MapPreview"', content)

    def test_manifest_rejects_a_dependency_staged_after_its_dependent(self) -> None:
        data = json.loads(MANIFEST.read_text(encoding="utf-8"))
        pack = next(item for item in data["packs"] if item["id"] == "worldgen")
        pack["mods"][0], pack["mods"][2] = pack["mods"][2], pack["mods"][0]
        with tempfile.TemporaryDirectory() as temp:
            bad_manifest = Path(temp) / "bad.json"
            bad_manifest.write_text(json.dumps(data), encoding="utf-8")
            result = subprocess.run(
                [sys.executable, str(PREPARE), "--manifest", str(bad_manifest)],
                cwd=ROOT, capture_output=True, text=True,
            )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("must appear before", result.stderr)


if __name__ == "__main__":
    unittest.main()
