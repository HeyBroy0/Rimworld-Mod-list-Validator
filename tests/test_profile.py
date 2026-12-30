from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from rimworld_validator.profile import ProfileImportError, import_mods_config


class ProfileImportTests(unittest.TestCase):
    def test_import_preserves_active_mod_order_and_known_expansions(self):
        xml = """<?xml version='1.0'?>
        <ModsConfigData>
          <version>1.6.4850 rev645</version>
          <activeMods><li>ludeon.rimworld</li><li>example.mod</li></activeMods>
          <knownExpansions><li>ludeon.rimworld.royalty</li></knownExpansions>
        </ModsConfigData>"""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ModsConfig.xml"
            path.write_text(xml, encoding="utf-8")
            snapshot = import_mods_config(path)
        self.assertEqual(snapshot.game_version, "1.6.4850 rev645")
        self.assertEqual(snapshot.active_mods, ("ludeon.rimworld", "example.mod"))
        self.assertEqual(snapshot.known_expansions, ("ludeon.rimworld.royalty",))

    def test_duplicate_package_ids_are_reported(self):
        xml = """<ModsConfigData><version>1.6</version><activeMods>
        <li>ludeon.rimworld</li><li>example.mod</li><li>example.mod</li>
        </activeMods></ModsConfigData>"""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ModsConfig.xml"
            path.write_text(xml, encoding="utf-8")
            snapshot = import_mods_config(path)
        self.assertEqual(snapshot.duplicate_package_ids, ("example.mod",))

    def test_rejects_wrong_root_element(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ModsConfig.xml"
            path.write_text("<WrongRoot />", encoding="utf-8")
            with self.assertRaisesRegex(ProfileImportError, "Expected root element"):
                import_mods_config(path)


if __name__ == "__main__":
    unittest.main()
