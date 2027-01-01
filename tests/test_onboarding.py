import asyncio
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import httpx

from backend import journal, main, onboarding, recovery, store, syllabus, transfer


class OnboardingTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "ROOT", self.root))
        store.initialize()
        self.epoch = self.status()["epoch"]

    def request(self, method, path, **kwargs):
        async def send():
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=main.app), base_url="http://localhost"
            ) as client:
                return await client.request(method, path, **kwargs)

        return asyncio.run(send())

    def status(self):
        return self.request("GET", "/api/state").json()["_onboarding"]

    def post(self, action, subjects=None, *, epoch=None):
        body = {"epoch": epoch or self.epoch}
        if subjects is not None:
            body["subjects"] = subjects
        return self.request(
            "POST",
            f"/api/onboarding/{action}",
            headers={"X-Tracker": "local"},
            json=body,
        )

    def biology(self):
        return {"code": "9700", "year": 2027, "stage": "AS", "papers": [1, 2, 3]}

    def test_catalogue_and_full_setup_independent_years(self):
        self.assertEqual(self.status()["status"], "fresh")
        data = self.request("GET", "/api/onboarding").json()["subjects"]
        expected = {
            "9700",
            "9701",
            "9702",
            "9708",
            "9709",
            "9609",
            "9618",
            "9231",
            "9990",
        }
        self.assertEqual(set(data), expected)
        self.assertEqual(
            data["9702"]["years"]["2027"]["sourceYears"], [2025, 2026, 2027]
        )
        self.assertEqual(
            data["9702"]["years"]["2028"]["sourceYears"], [2028, 2029, 2030]
        )
        self.assertEqual(
            data["9701"]["years"]["2027"]["sourceYears"], [2025, 2026, 2027]
        )
        self.assertEqual(
            data["9701"]["years"]["2028"]["sourceYears"], [2028, 2029, 2030]
        )
        years = {"9709": 2026, "9702": 2027, "9701": 2027, "9609": 2029, "9618": 2026}
        subjects = []
        for code, subject in data.items():
            year = years.get(code, 2028)
            stage = "A2" if code == "9231" else "A"
            group = subject["years"][str(year)]["routes"][stage][0]
            subjects.append(
                {
                    "code": code,
                    "year": year,
                    "stage": stage,
                    "papers": group,
                    "series": subject["series"][0],
                }
            )

        self.assertEqual(self.post("finish", subjects).status_code, 200)
        state = main.state()
        self.assertEqual(self.status()["status"], "completed")
        self.assertEqual({subject["code"] for subject in state["subjects"]}, expected)
        self.assertFalse(
            state["attempts"]
            or state["papers"]
            or state["thresholds"]
            or state["exams"]
        )
        uid_by_code = {subject["code"]: subject["id"] for subject in state["subjects"]}
        with store.database(write=False) as db:
            meta = syllabus.metadata(db)
            self.assertGreater(len(meta["links"]), 100)
            for selection in subjects:
                code, year, papers = (
                    selection["code"],
                    selection["year"],
                    selection["papers"],
                )
                uid = uid_by_code[code]
                entry = syllabus.edition_for(code, year)
                matching = next(
                    row for row in meta["selections"] if row["subject"] == uid
                )
                self.assertEqual(
                    (matching["year"], matching["edition"], matching["papers"]),
                    (year, entry["edition"], papers),
                )
                self.assertEqual(
                    {
                        int(row["name"])
                        for row in state["components"]
                        if row["subject"] == uid
                    },
                    set(papers),
                )
                expected_nodes = [
                    node["key"]
                    for node in syllabus.population_topics(entry)
                    if set(node["papers"]).intersection(papers)
                ]
                views = syllabus.topic_views(db)
                ordered = sorted(
                    (views[link["topic"]][0]["order"], link["node"])
                    for link in meta["links"]
                    if link["subject"] == uid
                )
                self.assertEqual([node for _, node in ordered], expected_nodes)
            self.assertEqual(
                onboarding.metadata(db)["subjects"],
                sorted(subjects, key=lambda row: row["code"]),
            )
        self.assertEqual(self.post("finish", list(reversed(subjects))).status_code, 200)
        self.assertEqual(main.state(), state)
        self.assertEqual(self.post("finish", [self.biology()]).status_code, 409)

    def set_practical(self, subject, enabled):
        return self.request(
            "PUT",
            f"/api/subjects/{subject}/practical",
            headers={"X-Tracker": "local"},
            json={"enabled": enabled, "epoch": self.status()["epoch"]},
        )

    def test_optional_practicals_and_settings_preserve_history(self):
        sciences = ["9700", "9701", "9702"]
        subjects = [
            {"code": code, "year": 2027, "stage": "A", "papers": [1, 2, 4, 5]}
            for code in sciences
        ]
        self.assertEqual(self.post("finish", subjects).status_code, 200)
        self.assertEqual(self.post("finish", subjects).status_code, 200)
        state = main.state()
        self.assertEqual(
            {row["name"] for row in state["components"]}, {"1", "2", "4", "5"}
        )
        self.assertTrue(
            all(
                not value
                for value in main.state_with_versions()["_practicalTracking"].values()
            )
        )
        with store.database(write=False) as db:
            metadata = syllabus.metadata(db)
            self.assertTrue(
                all(row["papers"] == [1, 2, 3, 4, 5] for row in metadata["selections"])
            )
            self.assertFalse(
                any(row["node"].startswith("p3") for row in metadata["links"])
            )
            self.assertTrue(
                any(row["node"].startswith("p5") for row in metadata["links"])
            )
        for subject in state["subjects"]:
            uid = subject["id"]
            self.assertEqual(self.set_practical(uid, True).status_code, 200)
            variants = [
                row
                for row in main.state()["components"]
                if row["subject"] == uid and row["name"] == "3"
            ]
            self.assertTrue(variants)
            with store.database() as db:
                paper = store.save(
                    db,
                    "papers",
                    {
                        "id": str(uuid4()),
                        "component": variants[0]["id"],
                        "year": 2025,
                        "session": "Oct/Nov",
                    },
                )
                store.save(
                    db,
                    "attempts",
                    {
                        "id": str(uuid4()),
                        "paper": paper["id"],
                        "day": "2026-01-01",
                        "status": "Completed",
                        "earned": 30,
                        "maximum": 40,
                    },
                )
                before = store.snapshot(db)
                associations = syllabus.metadata(db)
            self.assertEqual(self.set_practical(uid, False).status_code, 200)
            self.assertFalse(main.state_with_versions()["_practicalTracking"][uid])
            with store.database(write=False) as db:
                self.assertEqual(store.snapshot(db), before)
                self.assertEqual(syllabus.metadata(db), associations)
                self.assertIn(uid, syllabus.disabled_practicals(db))
        with store.database() as db:
            payload = transfer.backup(db)
            self.assertEqual(len(payload["disabledPracticals"]), 3)
            transfer.restore(db, payload, True)
            self.assertEqual(transfer.backup(db), payload)
        store.initialize()
        self.assertTrue(
            all(
                not value
                for value in main.state_with_versions()["_practicalTracking"].values()
            )
        )

    def test_v6_upgrade_preserves_exercise_and_setup_receipt(self):
        with patch.object(store, "ROOT", self.root / "v6"):
            with patch.object(store, "MIGRATIONS", store.MIGRATIONS[:6]):
                store.initialize()
                with store.database() as db:
                    subject = store.save(
                        db,
                        "subjects",
                        {"id": str(uuid4()), "code": "9701", "name": "Chemistry"},
                    )
                    component = store.save(
                        db,
                        "components",
                        {
                            "id": str(uuid4()),
                            "name": "3",
                            "variant": "3",
                            "subject": subject["id"],
                            "stage": "AS",
                        },
                    )
                    store.save(
                        db,
                        "papers",
                        {
                            "id": str(uuid4()),
                            "component": component["id"],
                            "year": 2025,
                            "session": "Oct/Nov",
                        },
                    )
                    onboarding.save(
                        db, "completed", [{**self.biology(), "series": None}]
                    )
                    backup = transfer.backup(db)
            store.initialize()
            with store.database(write=False) as db:
                self.assertEqual(transfer.backup(db), backup)
                self.assertEqual(syllabus.disabled_practicals(db), [])
            self.assertTrue(
                main.state_with_versions()["_practicalTracking"][subject["id"]]
            )

    def test_invalid_choices_never_write(self):
        for changes in (
            {"code": "0000"},
            {"year": 2024},
            {"year": "2027"},
            {"stage": "A2"},
            {"papers": [1, 3]},
            {"papers": [1, 2, 33]},
            {"code": "9709", "stage": "A", "papers": [1, 3, 4, 6]},
            {"code": "9231", "stage": "AS", "papers": [1, 3], "series": "Feb/Mar"},
        ):
            with self.subTest(changes=changes):
                self.assertEqual(
                    self.post("finish", [{**self.biology(), **changes}]).status_code,
                    422,
                )
        self.assertEqual(self.post("finish", [self.biology()] * 2).status_code, 422)
        self.assertEqual(self.post("finish", []).status_code, 422)
        self.assertEqual(
            self.post("finish", [self.biology()], epoch=str(uuid4())).status_code, 409
        )
        self.assertEqual(self.status()["status"], "fresh")
        self.assertFalse(any(main.state().values()))

    def test_failure_rolls_back_and_retry_is_idempotent(self):
        request = [
            {**self.biology(), "papers": [1, 2]},
            {"code": "9990", "year": 2028, "stage": "AS", "papers": [1, 2]},
        ]
        original = main.apply_syllabus_plan

        def fail_late(db, plan, choices, add_components):
            result = original(db, plan, choices, add_components)
            if plan["edition"].startswith("9990"):
                raise ValueError("Injected failure during final import")
            return result

        with patch.object(main, "apply_syllabus_plan", side_effect=fail_late):
            self.assertEqual(self.post("finish", request).status_code, 422)
        with store.database(write=False) as db:
            self.assertEqual(onboarding.status(db), "fresh")
            self.assertFalse(any(store.snapshot(db).values()))
            self.assertFalse(any(syllabus.metadata(db).values()))
            self.assertFalse(syllabus.disabled_practicals(db))
            self.assertFalse(db.execute("SELECT 1 FROM sync_changes").fetchone())
        self.assertEqual(self.post("finish", request).status_code, 200)
        result = main.state()
        self.assertEqual(self.post("finish", request).status_code, 200)
        self.assertEqual(main.state(), result)

    def restart_status(self, expected):
        result = subprocess.run(
            [
                sys.executable,
                "-c",
                "from backend import main,store; store.initialize(); print(main.state_with_versions()['_onboarding']['status'])",
            ],
            env={**os.environ, "TRACKER_DATA": str(self.root)},
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertEqual(result.stdout.strip(), expected)

    def test_skip_restart_and_backup_restore(self):
        self.assertEqual(self.post("skip").status_code, 200)
        self.assertEqual(self.post("skip").status_code, 200)
        self.restart_status("skipped")
        with store.database(write=False) as db:
            skipped = transfer.backup(db)
        self.assertEqual(
            self.post("finish", [{**self.biology(), "series": "May/Jun"}]).status_code,
            200,
        )
        self.restart_status("completed")
        with store.database(write=False) as db:
            completed = transfer.backup(db)
        with store.database() as db:
            transfer.restore(db, skipped, False)
            self.assertEqual(transfer.backup(db), completed)
            transfer.restore(db, skipped, True)
            self.assertEqual(transfer.backup(db), skipped)
        self.assertEqual(self.status()["status"], "skipped")
        self.assertEqual(self.post("finish", [self.biology()]).status_code, 409)
        with store.database() as db:
            transfer.restore(db, completed, True)
            self.assertEqual(transfer.backup(db), completed)
        self.assertEqual(self.status()["status"], "completed")
        bad = {**completed, "onboarding": {"status": "completed", "subjects": []}}
        with self.assertRaises(ValueError):
            recovery.stage(bad)

    def test_existing_workspace_and_deleted_study_history_are_protected(self):
        identifier = str(uuid4())
        with store.database() as db:
            store.save(
                db, "subjects", {"id": identifier, "code": "CUSTOM", "name": "Example"}
            )
            store.save(
                db,
                "topics",
                {
                    "id": str(uuid4()),
                    "subject": identifier,
                    "name": "Custom",
                    "version": "Local",
                },
            )
        previous = main.state()
        self.assertEqual(self.status()["status"], "existing")
        self.assertEqual(self.post("finish", [self.biology()]).status_code, 409)
        self.assertEqual(self.post("skip").status_code, 409)
        self.assertEqual(main.state(), previous)

        with store.database() as db:
            for kind in ("topics", "subjects"):
                for row in previous[kind]:
                    journal.apply(db, [journal.Change(kind, row["id"], None)])
        self.assertEqual(self.status()["status"], "existing")
        self.assertEqual(self.post("finish", [self.biology()]).status_code, 409)

    def test_v5_and_legacy_backup_never_trigger_onboarding(self):
        with patch.object(store, "ROOT", self.root / "legacy"):
            with patch.object(store, "MIGRATIONS", store.MIGRATIONS[:5]):
                store.initialize()
            with store.database(write=False) as db:
                legacy = transfer.backup(db)
            store.initialize()
            with store.database(write=False) as db:
                self.assertEqual(
                    db.execute("PRAGMA user_version").fetchone(),
                    (len(store.MIGRATIONS),),
                )
                self.assertEqual(onboarding.status(db), "existing")
                self.assertEqual(transfer.backup(db), legacy)
        with store.database() as db:
            transfer.restore(db, legacy, True)
            self.assertEqual(onboarding.status(db), "existing")
