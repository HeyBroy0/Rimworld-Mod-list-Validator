from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from rimworld_validator.workshop import (
    WorkshopIngestionError,
    ingest_profile,
    load_steam_database,
    resolve_workshop_ids,
)


class WorkshopIngestionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.profile = self.root / "ModsConfig.xml"
        self.profile.write_text(
            "<ModsConfigData><version>1.6</version><activeMods>"
            "<li>ludeon.rimworld</li><li>example.alpha</li><li>example.beta</li>"
            "</activeMods></ModsConfigData>", encoding="utf-8"
        )
        self.database = self.root / "steamDB.json"
        self.database.write_text(json.dumps({
            "version": 1,
            "database": {
                "1234567890": {"packageId": "example.alpha"},
                "9876543210": {"packageId": "example.beta"},
            },
        }), encoding="utf-8")
        self.steamcmd = self.root / "steamcmd"
        self.steamcmd.write_text("", encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def test_rimsort_database_resolves_package_ids_to_published_file_ids(self):
        database = load_steam_database(self.database)
        resolved, findings = resolve_workshop_ids(["example.alpha", "example.unknown"], database)
        self.assertEqual(resolved, {"example.alpha": "1234567890"})
        self.assertEqual(findings[0]["status"], "unmapped")

    def test_ambiguous_mapping_is_not_downloaded(self):
        database = {
            "1234567890": {"packageId": "example.alpha"},
            "1234567891": {"packageId": "example.alpha"},
        }
        resolved, findings = resolve_workshop_ids(["example.alpha"], database)
        self.assertEqual(resolved, {})
        self.assertEqual(findings[0]["status"], "ambiguous")

    def test_download_is_verified_and_content_hash_recorded(self):
        root = self.root / "steam"
        content = root / "steamapps" / "workshop" / "content" / "294100"
        def fake_runner(command, **kwargs):
            self.assertIn("+login", command)
            self.assertIn("anonymous", command)
            self.assertIn("+workshop_download_item", command)
            workshop_id = command[command.index("+workshop_download_item") + 2]
            if workshop_id == "9876543210":
                return SimpleNamespace(returncode=1, stderr="synthetic download failure", stdout="")
            item = content / workshop_id
            about = item / "About"
            about.mkdir(parents=True)
            (about / "About.xml").write_text(
                "<ModMetaData><packageId>example.alpha</packageId></ModMetaData>",
                encoding="utf-8",
            )
            (about / "PublishedFileId.txt").write_text("1234567890", encoding="utf-8")
            return SimpleNamespace(returncode=0, stderr="", stdout="")
        with patch("rimworld_validator.workshop.time.sleep"):
            report = ingest_profile(
                self.profile, self.database, root, steamcmd=self.steamcmd,
                retries=0, runner=fake_runner,
            )
        self.assertEqual(report["verifiedCount"], 1)
        self.assertEqual(report["items"][0]["status"], "base-game")
        alpha = next(x for x in report["items"] if x["packageId"] == "example.alpha")
        self.assertEqual(alpha["status"], "verified")
        self.assertEqual(alpha["workshopId"], "1234567890")
        self.assertEqual(len(alpha["contentSha256"]), 64)
        beta = next(x for x in report["items"] if x["packageId"] == "example.beta")
        self.assertEqual(beta["status"], "download-failed")
        self.assertFalse(report["complete"])

    def test_package_id_mismatch_is_rejected(self):
        root = self.root / "steam"
        content = root / "steamapps" / "workshop" / "content" / "294100"
        def fake_runner(command, **kwargs):
            item = content / "1234567890" / "About"
            item.mkdir(parents=True)
            (item / "About.xml").write_text(
                "<ModMetaData><packageId>someone.elses.mod</packageId></ModMetaData>",
                encoding="utf-8",
            )
            return SimpleNamespace(returncode=0, stderr="", stdout="")
        with patch("rimworld_validator.workshop.time.sleep"):
            report = ingest_profile(
                self.profile, self.database, root, steamcmd=self.steamcmd,
                retries=0, runner=fake_runner,
            )
        alpha = next(x for x in report["items"] if x["packageId"] == "example.alpha")
        self.assertEqual(alpha["status"], "package-id-mismatch")

    def test_profile_without_active_mods_is_rejected(self):
        self.profile.write_text("<ModsConfigData><activeMods /></ModsConfigData>", encoding="utf-8")
        with self.assertRaises(WorkshopIngestionError):
            ingest_profile(self.profile, self.database, self.root / "steam", steamcmd=self.steamcmd)
