import csv
import io
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import UUID, uuid4

from fastapi import HTTPException
from pydantic import ValidationError

from backend import main, store, transfer


def uid():
    return str(uuid4())


class WorkspaceTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = patch.object(store, "ROOT", Path(temp.name))
        root.start()
        self.addCleanup(root.stop)
        store.initialize()
        self.subject = main.state()["subjects"][0]["id"]
        self.component = self.add(
            "components", subject=self.subject, name="1", variant="2", stage="AS"
        )
        self.paper = self.add(
            "papers", component=self.component["id"], year=2025, session="May/Jun"
        )
        self.topic = self.add(
            "topics", subject=self.subject, name="Test topic", version="Test syllabus"
        )

    def add(self, table, **fields):
        key = uid()
        return main.write(table, UUID(key), {"id": key, **fields})

    def attempt(self, **fields):
        return self.add("attempts", paper=self.paper["id"], day="2026-01-12", **fields)

    def test_draft_retakes_and_restart(self):
        draft = self.attempt()
        self.assertIsNone(draft["earned"])
        completed = main.write(
            "attempts",
            UUID(draft["id"]),
            {
                **draft,
                "status": "Completed",
                "earned": 0,
                "maximum": 10,
                "_previous": draft,
            },
        )
        self.assertEqual(completed["earned"], 0)
        self.attempt(status="Completed", earned=8, maximum=10)
        state = subprocess.check_output(
            [
                sys.executable,
                "-c",
                "import json;from backend import main,store;store.initialize();print(json.dumps(main.state()))",
            ],
            env={**os.environ, "TRACKER_DATA": str(store.ROOT)},
        )
        self.assertEqual(json.loads(state), main.state())

    def test_partial_and_detailed_validation(self):
        row = {"label": "2(a)(i)", "earned": 0, "maximum": 3, "topic": self.topic["id"]}
        for earned, maximum in [
            (None, 10),
            (11, 10),
            (-1, 10),
            (0, 0),
            (float("nan"), 3),
            (float("inf"), 4),
        ]:
            with self.assertRaises(ValidationError):
                self.attempt(status="Completed", earned=earned, maximum=maximum)
        for r in [{**row, "earned": None}, {**row, "maximum": 0}, {**row, "earned": 4}]:
            with self.assertRaises(ValidationError):
                self.attempt(mode="Detailed", status="Completed", rows=[r])
        with self.assertRaises(ValidationError):
            self.attempt(
                mode="Partial", status="Completed", earned=9, maximum=10, rows=[row]
            )
        self.attempt(
            mode="Partial", status="Completed", earned=7, maximum=10, rows=[row]
        )
        self.attempt(mode="Detailed", status="Completed", rows=[row])
        with self.assertRaises(ValueError):
            main.delete("topics", UUID(self.topic["id"]), True)
        with self.assertRaises(ValueError):
            self.attempt(rows=[{**row, "topic": uid()}])

    def test_duplicates_foreign_keys_and_stale_updates(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.add(
                "papers", component=self.component["id"], year=2025, session="May/Jun"
            )
        with self.assertRaises(sqlite3.IntegrityError):
            self.add("papers", component=uid(), year=2025, session="May/Jun")
        with self.assertRaises(HTTPException):
            main.write("papers", UUID(self.paper["id"]), self.paper.copy())
        self.attempt()
        with self.assertRaises(sqlite3.IntegrityError):
            main.delete("papers", UUID(self.paper["id"]), True)
        with self.assertRaises(ValueError):
            main.write(
                "papers",
                UUID(self.paper["id"]),
                {**self.paper, "year": 2023, "_previous": self.paper},
            )

    def test_csv_preview_roundtrip_and_atomic_conflict(self):
        original = self.attempt(notes='Line one, "quoted"\nLine two')
        with store.database() as db:
            content = transfer.export_csv(db)
        main.delete("attempts", UUID(original["id"]), True)
        with store.database() as db:
            self.assertEqual(transfer.import_csv(db, content)["added"], 1)
            db.rollback()
        self.assertFalse(main.state()["attempts"])
        with store.database() as db:
            self.assertEqual(transfer.import_csv(db, content)["added"], 1)
            self.assertEqual(transfer.import_csv(db, content)["added"], 0)
        self.assertEqual(main.state()["attempts"], [original])
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow(transfer.HEADER)
        for record in [{**original, "id": uid()}, {**original, "notes": "collision"}]:
            writer.writerow(["attempts", record["id"], json.dumps(record)])
        with self.assertRaises(ValueError), store.database() as db:
            transfer.import_csv(db, out.getvalue())
        self.assertEqual(main.state()["attempts"], [original])

    def test_threshold_csv_exact_variant_and_order(self):
        raw = (
            ",".join(transfer.THRESHOLD_COLUMNS)
            + "\n9709,2025,May/Jun,1,2,test reference,page 3,true,8,6,,,\n"
        )
        with store.database() as db:
            self.assertEqual(transfer.import_thresholds(db, raw)["added"], 1)
            self.assertEqual(transfer.import_thresholds(db, raw)["skipped"], 1)
            with self.assertRaises(ValueError):
                transfer.import_thresholds(db, raw.replace(",1,2,", ",1,3,"))
        with self.assertRaises(ValidationError):
            self.add(
                "thresholds",
                paper=self.paper["id"],
                source="Test",
                provenance="Test",
                verified=True,
                bounds={"A": 3, "B": 5},
            )

    def test_full_backup_pdf_restore_and_rollback(self):
        raw = b"%PDF-1.4\nSynthetic fixture\n"
        digest = transfer.put_blob(raw)
        with store.database() as db:
            store.save(
                db,
                "attachments",
                {
                    "id": uid(),
                    "paper": self.paper["id"],
                    "digest": digest,
                    "name": "test.pdf",
                    "role": "Completed work",
                },
            )
        with store.database() as db:
            snapshot = transfer.backup(db)
        self.attempt()
        with store.database() as db:
            transfer.restore(db, snapshot, False)
            db.rollback()
        self.assertEqual(len(main.state()["attempts"]), 1)
        with self.assertRaises(ValueError), store.database() as db:
            transfer.restore(db, {**snapshot, "files": {}}, False)
        with store.database() as db:
            transfer.restore(db, snapshot, True)
            self.assertEqual(transfer.backup(db), snapshot)
        self.assertEqual((store.ROOT / "attachments" / digest).read_bytes(), raw)
        previous = list((store.ROOT / "backups").glob("*.json"))
        self.assertEqual(
            len(json.loads(previous[0].read_text())["tables"]["attempts"]), 1
        )
