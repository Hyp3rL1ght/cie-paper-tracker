import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import httpx

from backend import appearance, main, recovery, store, transfer


class DesktopPreferencesTest(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(
            patch.object(appearance, "FILE", self.base / "app" / "appearance")
        )
        self.enterContext(patch.object(store, "ROOT", self.base / "first-workspace"))
        store.initialize()

    def request(self, method, path, **kwargs):
        async def send():
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=main.app), base_url="http://localhost"
            ) as client:
                return await client.request(
                    method, path, headers={"X-Tracker": "local"}, **kwargs
                )

        return asyncio.run(send())

    def rename(self, name, epoch=None):
        return self.request(
            "PUT",
            "/api/workspace/name",
            json={
                "name": name,
                "epoch": epoch or self.workspace()["epoch"],
            },
        )

    def workspace(self):
        return self.request("GET", "/api/state").json()["_workspace"]

    def test_workspace_name_default_validation_restart_and_isolation(self):
        before = self.workspace()
        self.assertEqual(before["name"], "first-workspace")
        self.assertEqual(before["directory"], str(store.ROOT))
        for name in ["", " ", "a" * 81, "line\nbreak", 80]:
            self.assertEqual(self.rename(name).status_code, 422)
        self.assertEqual(self.rename("Stale page", str(uuid4())).status_code, 409)
        self.assertEqual(self.rename("  AS Level 2027  ").status_code, 200)
        store.initialize()
        self.assertEqual(self.workspace()["name"], "AS Level 2027")
        self.assertEqual(self.workspace()["directory"], before["directory"])
        with patch.object(store, "ROOT", self.base / "second-workspace"):
            store.initialize()
            self.assertEqual(self.workspace()["name"], "second-workspace")
            self.assertEqual(self.rename("Other").status_code, 200)
        self.assertEqual(self.workspace()["name"], "AS Level 2027")
        self.assertEqual(self.rename(None).status_code, 200)
        self.assertEqual(self.workspace()["name"], "first-workspace")

    def test_appearance_is_shared_and_defaults_to_dark(self):
        def preload():
            response = self.request("GET", "/appearance.js")
            self.assertEqual(response.headers["cache-control"], "no-store")
            return response.text

        self.assertIn('"dark"', preload())
        for mode in ["light", "system", "dark"]:
            self.assertEqual(
                self.request("PUT", "/api/appearance", json={"mode": mode}).status_code,
                200,
            )
            self.assertIn(json.dumps(mode), preload())
            with patch.object(store, "ROOT", self.base / "another-workspace"):
                store.initialize()
                self.assertIn(json.dumps(mode), preload())
                with store.database(write=False) as db:
                    self.assertNotIn("appearance", transfer.backup(db))
        self.assertEqual(
            self.request("PUT", "/api/appearance", json={"mode": "other"}).status_code,
            422,
        )
        self.assertFalse(any(main.state().values()))

    def test_name_backup_preview_restore_and_legacy_fallback(self):
        with store.database() as db:
            subject = store.save(
                db,
                "subjects",
                {"id": str(uuid4()), "code": "9701", "name": "Chemistry"},
            )
            legacy = transfer.backup(db)
        self.assertEqual(self.rename("Science revision").status_code, 200)
        with store.database(write=False) as db:
            named = transfer.backup(db)
        self.assertEqual(named["workspaceName"], "Science revision")
        self.assertEqual(named["tables"], legacy["tables"])
        with self.assertRaises(ValueError):
            recovery.stage({**named, "workspaceName": ["bad"]})
        with patch.object(store, "ROOT", self.base / "restore-destination"):
            store.initialize()
            with store.database() as db:
                transfer.restore(db, named, False)
            self.assertEqual(self.workspace()["name"], "restore-destination")
            with store.database() as db:
                transfer.restore(db, named, True)
            self.assertEqual(self.workspace()["name"], "Science revision")
            self.assertEqual(self.workspace()["directory"], str(store.ROOT))
            self.assertEqual(main.state()["subjects"], [subject])
            with store.database() as db:
                transfer.restore(db, legacy, True)
            self.assertEqual(self.workspace()["name"], "restore-destination")
        self.assertEqual(self.workspace()["name"], "Science revision")

    def test_v7_migration_keeps_data_and_uses_folder_name(self):
        with patch.object(store, "ROOT", self.base / "legacy-workspace"):
            with patch.object(store, "MIGRATIONS", store.MIGRATIONS[:7]):
                store.initialize()
                with store.database() as db:
                    store.save(
                        db,
                        "subjects",
                        {"id": str(uuid4()), "code": "9702", "name": "Physics"},
                    )
                    backup = transfer.backup(db)
            store.initialize()
            self.assertEqual(self.workspace()["name"], "legacy-workspace")
            with store.database(write=False) as db:
                self.assertEqual(transfer.backup(db), backup)
