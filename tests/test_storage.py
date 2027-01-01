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

from backend import cambridge, main, recovery, store, transfer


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
        self.subject = self.add("subjects", code="9709", name="Mathematics")["id"]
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

    def test_question_notes_restart_and_portable_restore(self):
        note = "Check the units.\nTry the alternative method."
        rows = [
            {
                "label": "2(a)(i)",
                "earned": 3,
                "maximum": 3,
                "note": note,
                "category": "Careless error",
            },
            {
                "label": "2(a)(ii)",
                "earned": 1,
                "maximum": 3,
                "topic": self.topic["id"],
                "category": "Calculation error",
            },
        ]
        draft = self.attempt(mode="Detailed", rows=rows)
        restarted = subprocess.check_output(
            [
                sys.executable,
                "-c",
                "import json;from backend import main,store;store.initialize();print(json.dumps(main.state()))",
            ],
            env={**os.environ, "TRACKER_DATA": str(store.ROOT)},
        )
        self.assertEqual(json.loads(restarted)["attempts"], [draft])
        self.assertEqual(draft["rows"][1]["note"], "")

        def edit(attempt, **changes):
            return main.write(
                "attempts",
                UUID(attempt["id"]),
                {**attempt, **changes, "_previous": attempt},
            )

        completed = edit(draft, status="Completed")
        self.assertEqual(completed["rows"], draft["rows"])
        revised = edit(
            completed,
            rows=[
                rows[0],
                {**rows[1], "note": "Show working.", "category": "Wrong sign in Δp"},
            ],
        )
        with self.assertRaises(ValidationError):
            edit(revised, rows=[{**rows[0], "note": "x" * 4001}])
        with store.database() as db:
            snapshot = json.loads(json.dumps(transfer.backup(db)))

        cleared = edit(
            revised, rows=[{**rows[0], "note": "", "category": None}, rows[1]]
        )
        self.assertEqual([row["note"] for row in cleared["rows"]], ["", ""])
        self.assertEqual(
            [row["category"] for row in cleared["rows"]], [None, "Calculation error"]
        )
        with (
            tempfile.TemporaryDirectory() as destination,
            patch.object(store, "ROOT", Path(destination)),
        ):
            store.initialize()
            with store.database() as db:
                transfer.restore(db, snapshot, True)
            self.assertEqual(main.state()["attempts"], [revised])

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
            main.delete(
                "topics",
                UUID(self.topic["id"]),
                True,
                main.state_with_versions()["_deleteVersions"][
                    "topics/" + self.topic["id"]
                ],
            )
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
        with self.assertRaises(ValueError):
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
        main.delete(
            "attempts",
            UUID(original["id"]),
            True,
            main.state_with_versions()["_deleteVersions"]["attempts/" + original["id"]],
        )
        with store.database() as db:
            with self.assertRaisesRegex(ValueError, "Preview"):
                transfer.import_csv(db, content)
            stats, review = transfer.import_csv(db, content, preview=True)
            self.assertEqual(stats["recoveries"], 1)
            self.assertEqual(stats["added"], 1)
        self.assertFalse(main.state()["attempts"])
        with store.database() as db:
            self.assertEqual(
                transfer.import_csv(db, content, review=review)["added"], 1
            )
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
        pre_restore = json.loads(previous[0].read_text(encoding="utf-8"))
        self.assertEqual(len(pre_restore["tables"]["attempts"]), 1)

    def test_pdf_publish_retries_directory_flush_before_record_write(self):
        raw = b"%PDF-1.4\nflush test"
        flush = recovery.sync_dir
        folder = store.ROOT / "attachments"

        def fail_attachment_flush(path):
            if path == folder:
                raise OSError("attachment directory flush failed")
            flush(path)

        with patch.object(recovery, "sync_dir", side_effect=fail_attachment_flush):
            for _ in range(2):
                with self.assertRaisesRegex(
                    OSError, "attachment directory flush failed"
                ):
                    self.attachment(self.paper["id"], raw)
                self.assertEqual(main.state()["attachments"], [])
        attachment = self.attachment(self.paper["id"], raw)
        self.assertEqual((folder / attachment["digest"]).read_bytes(), raw)

    def attachment(self, paper, content):
        digest = transfer.put_blob(content)
        with store.database() as db:
            return store.save(
                db,
                "attachments",
                {
                    "id": uid(),
                    "paper": paper,
                    "digest": digest,
                    "name": "test.pdf",
                    "role": "Completed work",
                },
            )

    def test_paper_preview_cancel_stale_counts_and_cascade(self):
        paper = UUID(self.paper["id"])
        other = self.add(
            "papers", component=self.component["id"], year=2025, session="Oct/Nov"
        )
        self.attempt(
            status="Completed",
            mode="Detailed",
            rows=[
                {
                    "label": "1",
                    "earned": 3,
                    "maximum": 4,
                    "topic": self.topic["id"],
                    "note": "Test mistake",
                }
            ],
        )
        self.attempt()
        self.add("attempts", paper=other["id"], day="2026-01-12")
        shared = self.attachment(str(paper), b"%PDF-1.4 test shared")
        self.attachment(other["id"], b"%PDF-1.4 test shared")
        own = self.attachment(str(paper), b"%PDF-1.4 test unshared")
        self.add(
            "thresholds",
            paper=str(paper),
            source="Test",
            provenance="Test",
            verified=False,
            bounds={"A": 3},
        )
        before = main.state()
        preview = main.preview_paper_deletion(paper)
        self.assertEqual(
            {k: v for k, v in preview.items() if k != "revision"},
            {
                "completed": 1,
                "drafts": 1,
                "attachments": 2,
                "thresholds": 1,
                "questions": 1,
                "mistakes": 1,
            },
        )
        # Cancel closes the dialog after this read-only request.
        self.assertEqual(main.state(), before)
        self.attempt()
        with self.assertRaises(HTTPException) as stale:
            main.delete_paper(paper, preview["revision"])
        self.assertEqual(stale.exception.status_code, 409)
        self.assertEqual(len(main.state()["attempts"]), 4)
        main.delete_paper(paper, main.preview_paper_deletion(paper)["revision"])
        after = main.state()
        for table in ("subjects", "components", "topics", "exams"):
            self.assertEqual(before[table], after[table])
        self.assertEqual(after["papers"], [other])
        self.assertEqual([a["paper"] for a in after["attempts"]], [other["id"]])
        self.assertEqual([a["paper"] for a in after["attachments"]], [other["id"]])
        self.assertEqual(after["thresholds"], [])
        self.assertTrue((store.ROOT / "attachments" / shared["digest"]).exists())
        self.assertFalse((store.ROOT / "attachments" / own["digest"]).exists())

    def test_cascade_rolls_back_all_dependents_and_files(self):
        paper = UUID(self.paper["id"])
        self.attempt()
        attachment = self.attachment(str(paper), b"%PDF-1.4 fixture")
        self.add(
            "thresholds",
            paper=str(paper),
            source="Test",
            provenance="Test",
            verified=True,
            bounds={"A": 3},
        )
        with store.database() as db:
            db.execute(
                "create trigger fail_paper before delete on papers begin select raise(abort,'injected failure'); end"
            )
        preview = main.preview_paper_deletion(paper)
        before = main.state()
        with self.assertRaises(sqlite3.IntegrityError):
            main.delete_paper(paper, preview["revision"])
        self.assertEqual(main.state(), before)
        self.assertTrue((store.ROOT / "attachments" / attachment["digest"]).exists())

    def test_lookup_cached_across_database_reopens(self):
        paper = UUID(self.paper["id"])
        attempt = self.attempt(status="Completed", earned=7, maximum=10)
        source = {
            "source": "https://www.cambridgeinternational.org/Images/test.pdf",
            "provenance": "Fixture",
            "verified": True,
            "maximum": 10,
            "bounds": {"A": 7},
        }
        with patch.object(cambridge, "retrieve", return_value=source) as retrieve:
            self.assertEqual(main.fetch_thresholds(paper)["status"], "fetched")
            retrieve.assert_called_once_with(
                cambridge.PaperIdentity("9709", 2025, "May/Jun", "1", "2")
            )
        store.initialize()
        with patch.object(
            cambridge, "retrieve", side_effect=AssertionError("Offline cache required")
        ):
            cached = main.fetch_thresholds(paper)
        self.assertEqual(cached["status"], "cached")
        self.assertEqual(cached["threshold"]["maximum"], 10)
        self.assertEqual(main.state()["attempts"], [attempt])
        with store.database() as db:
            backup = transfer.backup(db)
            transfer.restore(db, backup, False)
            self.assertEqual(transfer.backup(db), backup)

    def test_unavailable_lookup_and_existing_manual_set(self):
        paper = UUID(self.paper["id"])
        with patch.object(
            cambridge,
            "retrieve",
            side_effect=cambridge.LookupIssue("unavailable", "fixture"),
        ):
            self.assertEqual(main.fetch_thresholds(paper)["status"], "unavailable")
        self.assertEqual(main.state()["thresholds"], [])
        manual = self.add(
            "thresholds",
            paper=str(paper),
            source="Manual",
            provenance="Manual",
            verified=False,
            bounds={"A": 5},
        )
        with patch.object(
            cambridge, "retrieve", side_effect=AssertionError("Preserve manual entry")
        ):
            existing = main.fetch_thresholds(paper)
        self.assertEqual(existing, {"status": "existing", "threshold": manual})
