import json
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from backend import domain, journal, recovery, store, transfer


class AndroidCompatibility(unittest.TestCase):
    def test_shared_fixture(self):
        fixture = Path(__file__).parent / "fixtures" / "standalone.json"
        portable = json.loads(fixture.read_text(encoding="utf-8"))
        tables, files = recovery.stage(portable)
        self.assertEqual(tables, portable["tables"])
        self.assertFalse(files)
        with (
            TemporaryDirectory() as workspace,
            patch.object(store, "ROOT", Path(workspace)),
            closing(sqlite3.connect(":memory:")) as db,
        ):
            db.execute("PRAGMA foreign_keys=on")
            domain.schema(db)
            journal.schema(db)
            db.execute(
                "INSERT INTO sync_dataset VALUES(1,?,?,'dev',1)",
                (journal.uid(), journal.uid()),
            )
            for table, rows in tables.items():
                for row in rows:
                    domain.insert(db, table, row)
            journal.baseline(db)
            self.assertEqual(transfer.backup(db), portable)
            self.assertEqual(
                transfer.export_csv(db).replace("\r\n", "\n"),
                fixture.with_suffix(".csv").read_text(encoding="utf-8"),
            )
            android = Path("android/tracker/build/interop")
            if android.is_dir():
                exported = json.loads(
                    (android / "study.json").read_text(encoding="utf-8")
                )
                # A CSV merge retains all five original Android seed subjects.
                with closing(sqlite3.connect(":memory:")) as seeded:
                    domain.create_v1(seeded)
                    expected = domain.snapshot(seeded)
                for table, items in tables.items():
                    expected[table].extend(items)
                self.assertEqual(recovery.stage(exported)[0], expected)
                stats = transfer.import_csv(
                    db, (android / "study.csv").read_text(encoding="utf-8")
                )
                self.assertEqual(stats, {"added": 5, "skipped": 9})
                self.assertEqual(
                    domain.snapshot(db)["subjects"],
                    tables["subjects"] + expected["subjects"][:5],
                )
