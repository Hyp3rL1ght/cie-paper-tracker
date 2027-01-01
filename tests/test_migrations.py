import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from backend import domain, journal, main, recovery, store, transfer


def fixture(db):
    domain.create_v1(db)
    db.execute("pragma user_version=1")
    db.execute("delete from subjects where json_extract(doc,'$.code')='9618'")
    db.execute(
        "update subjects set doc=json_set(doc,'$.name','Edited') where json_extract(doc,'$.code')='9709'"
    )

    def add(table, **fields):
        return domain.insert(db, table, {"id": journal.uid(), **fields})["id"]

    subject = add("subjects", name="Fixture", code="FIX")
    topic = add("topics", subject=subject, version="v1", name="One")
    add("exams", subject=subject, name="Exam", day="2026-03-03")
    pdf = transfer.put_blob(b"%PDF-test shared")
    for variant in ["1", "2", "3"]:
        component = add(
            "components", subject=subject, name="1", variant=variant, stage="AS"
        )
        paper = add("papers", component=component, year=2025, session="May/Jun")
        add(
            "attachments",
            paper=paper,
            name="shared.pdf",
            role="Question paper",
            digest=pdf,
        )
        if variant != "3":
            add(
                "thresholds",
                paper=paper,
                source="Synthetic",
                provenance="Fixture",
                verified=variant == "1",
                bounds={"A": 8, "C": 6},
                maximum=10,
            )
        base = {"day": "2026-02-01", "paper": paper}
        add("attempts", **base, earned=0, notes="Draft")
        add("attempts", **base, status="Completed", earned=8, maximum=10)
        rows = [
            {
                "label": "2(a)",
                "topic": topic,
                "earned": 0,
                "maximum": 2,
                "note": "Note",
                "category": "Test",
                "resolved": True,
            },
            {"label": "2(b)", "earned": 6, "maximum": 8},
        ]
        add("attempts", **base, status="Completed", mode="Detailed", rows=rows)
        add(
            "attempts",
            **base,
            status="Completed",
            mode="Partial",
            earned=7,
            maximum=10,
            rows=rows[:1],
        )
        add(
            "attempts",
            **base,
            status="Completed",
            kind="Topical practice",
            earned=1,
            maximum=2,
        )


def analytics(state):
    return subprocess.check_output(
        [
            "node",
            "--experimental-strip-types",
            "--input-type=module",
            "-e",
            """import {summary,priorities} from './src/data.ts';
        import fs from 'node:fs';
        const d=JSON.parse(fs.readFileSync(0,'utf8'));
        console.log(JSON.stringify([summary(d.attempts,d),priorities(d.attempts,d)]))""",
        ],
        input=json.dumps(state).encode(),
    )


def history(db):
    return [
        db.execute(f"select * from {table} order by 1,2,3,4").fetchall()
        for table in ("sync_dataset", "sync_records", "sync_operations", "sync_changes")
    ]


class Isolated(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.enterContext(patch.object(store, "ROOT", self.root))

    def child(self, code):
        return subprocess.run(
            [
                sys.executable,
                "-c",
                "from backend import store,journal; import os; " + code,
            ],
            check=False,
            env={**os.environ, "TRACKER_DATA": str(self.root)},
            timeout=15,
        ).returncode


class Migration(Isolated):
    def setUp(self):
        super().setUp()
        with store.database() as db:
            fixture(db)
            self.original = domain.snapshot(db)
            self.manifest = recovery.verify(db, self.root, 1)

    def unchanged(self):
        with store.database() as db:
            self.assertEqual(db.execute("pragma user_version").fetchone(), (1,))
            self.assertEqual(recovery.verify(db, self.root, 1), self.manifest)
            self.assertEqual(domain.snapshot(db), self.original)

    def test_offline_copy_preserves_workspace_and_migrates_only_destination(self):
        backup = self.root / "backups" / "old.json"
        archive = self.root / "recovery" / "previous" / "manifest.json"
        for path in (backup, archive):
            path.parent.mkdir(parents=True)
            path.write_bytes(b"{}")
        original = recovery.workspace_hashes(self.root)
        with tempfile.TemporaryDirectory() as tmp:
            destination = Path(tmp) / "new-workspace"
            recovery.copy_offline_workspace(self.root, destination)
            self.assertTrue((destination / recovery.COPY_MARKER).is_file())
            with patch.object(store, "ROOT", destination):
                store.initialize()
                with store.database(write=False) as db:
                    self.assertEqual(
                        db.execute("pragma user_version").fetchone(),
                        (len(store.MIGRATIONS),),
                    )
                    self.assertEqual(domain.snapshot(db), self.original)
                self.assertEqual(
                    len(list(destination.glob("recovery/*/portable.json"))), 1
                )
            for path in (backup, archive):
                self.assertEqual(
                    (destination / path.relative_to(self.root)).read_bytes(), b"{}"
                )
        self.assertEqual(recovery.offline_schema(self.root), 1)
        self.assertEqual(recovery.workspace_hashes(self.root), original)

    def test_offline_copy_refuses_sidecars_and_existing_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            destination = Path(tmp) / "new-workspace"
            sidecar = self.root / "tracker.sqlite3-wal"
            sidecar.write_bytes(b"active-or-uncheckpointed")
            with self.assertRaisesRegex(ValueError, "sidecar files"):
                recovery.copy_offline_workspace(self.root, destination)
            self.assertFalse(destination.exists())
            sidecar.unlink()
            destination.mkdir()
            with self.assertRaises(FileExistsError):
                recovery.copy_offline_workspace(self.root, destination)
            self.assertEqual(list(destination.iterdir()), [])

    def test_equivalence_backups_repeat_and_replay(self):
        before = analytics(self.original)
        store.initialize()
        self.assertEqual(analytics(main.state()), before)
        with store.database() as db:
            self.assertEqual(
                recovery.verify(db, self.root, len(store.MIGRATIONS)), self.manifest
            )
            self.assertEqual(domain.snapshot(db), self.original)
            first = history(db)
            self.assertEqual(len(first[1]), sum(map(len, self.original.values())))
            self.assertEqual(len(first[1]), len(first[3]))
            self.assertEqual(
                db.execute(
                    "select distinct revision,deleted from sync_records"
                ).fetchall(),
                [(1, 0)],
            )
            self.assertEqual(
                db.execute(
                    "select count(distinct transaction_id) from sync_changes"
                ).fetchone(),
                (1,),
            )
            self.assertEqual(
                db.execute("select max(seq) from sync_changes").fetchone(),
                (len(first[1]),),
            )
            for expected, (kind, key, raw) in zip(
                (
                    (k, r["id"], r)
                    for k, rows in self.original.items()
                    for r in sorted(rows, key=lambda x: x["id"])
                ),
                db.execute("select kind,id,doc from sync_changes order by seq"),
                strict=True,
            ):
                self.assertEqual(expected, (kind, key, json.loads(raw)))
        (point,) = (self.root / "recovery").iterdir()
        with closing(sqlite3.connect(point / "tracker.sqlite3")) as db:
            self.assertEqual(recovery.verify(db, point, 1), self.manifest)
        self.assertEqual(
            recovery.stage(json.loads((point / "portable.json").read_bytes()))[0],
            self.original,
        )
        store.initialize()
        with store.database() as db:
            self.assertEqual(first, history(db))

    def test_concurrent_initialization(self):
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(lambda _: store.initialize(), range(4)))
        self.assertEqual(len(list((self.root / "recovery").iterdir())), 1)
        with store.database() as db:
            self.assertEqual(len(history(db)[3]), sum(map(len, self.original.values())))

    def test_migration_abort_points_and_retry(self):
        def fail_schema(db):
            db.execute("create table interrupted(id)")
            raise RuntimeError("injected")

        def fail_after_baseline(db):
            store.migrate_v2(db)
            raise RuntimeError("injected")

        for step in (fail_schema, fail_after_baseline):
            with (
                patch.object(store, "MIGRATIONS", (domain.create_v1, step)),
                self.assertRaisesRegex(RuntimeError, "injected"),
            ):
                store.initialize()
            self.unchanged()
        with (
            patch.object(journal, "_receipt", side_effect=RuntimeError("injected")),
            self.assertRaises(RuntimeError),
        ):
            store.initialize()
        self.unchanged()
        store.initialize()

    def test_process_death_during_backfill(self):
        self.assertEqual(
            self.child("journal._receipt=lambda *args:os._exit(73);store.initialize()"),
            73,
        )
        self.unchanged()
        store.initialize()

    def test_storage_preflight(self):
        with patch("backend.recovery.shutil.disk_usage") as usage:
            usage.return_value.free = 0
            with self.assertRaises(OSError):
                store.initialize()
        self.unchanged()

    def test_bad_relationship_and_newer_schema(self):
        with store.database() as db:
            db.execute(
                """update attempts set doc=json_set(doc,'$.rows[0].topic',?)
             where json_array_length(doc,'$.rows')>0""",
                (journal.uid(),),
            )
        with self.assertRaisesRegex(ValueError, "topic"):
            store.initialize()
        with store.database() as db:
            self.assertEqual(db.execute("pragma user_version").fetchone(), (1,))
            db.execute("pragma user_version=77")
        with self.assertRaisesRegex(RuntimeError, "Unsupported"):
            store.initialize()
        with store.database() as db:
            self.assertEqual(db.execute("pragma user_version").fetchone(), (77,))

    def test_unknown_or_incomplete_schema(self):
        with store.database() as db:
            db.execute("drop index unique_topics")
        with self.assertRaisesRegex(RuntimeError, "schema"):
            store.initialize()
        with store.database() as db:
            db.execute("pragma user_version=0")
        with self.assertRaisesRegex(RuntimeError, "non-empty"):
            store.initialize()


class Journal(Isolated):
    def setUp(self):
        super().setUp()
        store.initialize()
        with store.database() as db:
            self.group = journal.Group(journal.scope(db))
        self.a, self.b = [
            journal.Change("subjects", k, {"id": k, "name": k, "code": k}, 0)
            for k in (journal.uid(), journal.uid())
        ]

    def submit(self, *changes, group=None):
        with store.database() as db:
            return journal.apply(db, changes, group=group or self.group)

    def state(self):
        with store.database() as db:
            recovery.verify(db, self.root, len(store.MIGRATIONS))
            return domain.snapshot(db), history(db)

    def test_duplicate_concurrency_and_changed_groups(self):
        with ThreadPoolExecutor(4) as pool:
            results = list(pool.map(lambda _: self.submit(self.a, self.b), range(4)))
        self.assertTrue(all(r == results[0] for r in results))
        self.assertEqual([x["revision"] for x in results[0]], [1, 1])
        first = self.state()
        self.assertEqual(len(first[1][3]), 2)
        altered = journal.Change(
            "subjects",
            self.a.id,
            {**self.a.doc, "name": "changed"},
            0,
            self.a.operation,
        )
        for group in ((altered, self.b), (self.a,), (self.b, self.a), (self.a, self.a)):
            with self.assertRaises(ValueError):
                self.submit(*group)
        with self.assertRaises(ValueError):
            self.submit(self.a, group=journal.Group(self.group.workspace))
        self.assertEqual(first, self.state())

    def test_replay_after_update_restart_and_deletion(self):
        a = self.a
        initial = self.submit(a)
        with store.database() as db:
            store.save(db, "subjects", {**a.doc, "name": "new"})
        store.initialize()
        before = self.state()
        self.assertEqual(initial, self.submit(a))
        self.assertEqual(before, self.state())
        with store.database() as db:
            with self.assertRaisesRegex(ValueError, "Stale"):
                journal.apply(db, [journal.Change(a.kind, a.id, None, 1)])
            journal.apply(db, [journal.Change(a.kind, a.id, None, 2)])
            journal.apply(db, [journal.Change(a.kind, a.id, None)])
            self.assertEqual(journal.version(db, a.kind, a.id), (3, 1))
        self.assertEqual(initial, self.submit(a))
        self.assertNotIn(a.doc, main.state()["subjects"])

    def test_no_op_and_immutable_history(self):
        self.submit(self.a)
        before = self.state()
        with store.database() as db:
            store.save(db, self.a.kind, self.a.doc)
            for table in ("sync_operations", "sync_changes"):
                for op in [
                    f"delete from {table}",
                    f"update {table} set source='bad'",
                    f"insert or replace into {table} select * from {table} limit 1",
                ]:
                    with self.assertRaisesRegex(sqlite3.IntegrityError, "Immutable"):
                        db.execute(op)
        self.assertEqual(before, self.state())

    def test_write_failure_points(self):
        before = self.state()
        for table in ("subjects", "sync_changes", "sync_records", "sync_operations"):
            with (
                self.subTest(table=table),
                self.assertRaises(sqlite3.IntegrityError),
                store.database() as db,
            ):
                db.execute(f"""create temp trigger fail after insert on {table}
                    begin select raise(abort,'injected'); end""")
                journal.apply(db, [self.a])
            self.assertEqual(before, self.state())
        with store.database() as db:
            duplicate = journal.Change(
                self.b.kind, self.b.id, {**self.b.doc, "code": self.a.doc["code"]}
            )
            with self.assertRaises(sqlite3.IntegrityError):
                journal.apply(db, [self.a, duplicate])
        self.assertEqual(before, self.state())

    def test_full_disk_during_write(self):
        before = self.state()
        with (
            self.assertRaisesRegex(sqlite3.OperationalError, "full"),
            store.database() as db,
        ):
            pages = db.execute("pragma page_count").fetchone()[0]
            db.execute(f"pragma max_page_count={pages}")
            for i in range(200):
                key = journal.uid()
                store.save(db, "subjects", {"id": key, "name": "test", "code": key})
        self.assertEqual(before, self.state())

    def test_crash_before_and_after_commit(self):
        from textwrap import dedent

        before = self.state()
        for after in [False, True]:
            code = dedent(f"""
            with store.database() as db:
                journal.apply(db,[journal.{self.a!r}],group=journal.{self.group!r})
                if not {after}: os._exit(76)
            os._exit(77)
            """)
            self.assertEqual(self.child(f"exec({code!r})"), 77 if after else 76)
            if not after:
                self.assertEqual(before, self.state())
        committed = self.state()
        self.assertEqual(self.submit(self.a)[0]["revision"], 1)
        self.assertEqual(committed, self.state())

    def test_recovery_review_expiration_revision_and_history(self):
        self.submit(self.a, self.b)
        with store.database() as db:
            csv = transfer.export_csv(db)
            deletes = [journal.Change(c.kind, c.id, None) for c in (self.a, self.b)]
            journal.apply(db, deletes)
            before = history(db)
            stats, token = transfer.import_csv(db, csv, preview=True)
            self.assertEqual(stats["recoveries"], 2)
            with self.assertRaisesRegex(ValueError, "Deleted"):
                store.save(db, "subjects", self.a.doc)
            for text, proof in [(csv, None), (csv, "bad"), (csv + "\n", token)]:
                with self.assertRaisesRegex(ValueError, "Preview"):
                    transfer.import_csv(db, text, review=proof)
            with (
                patch("backend.transfer.time.time", return_value=9999999999),
                self.assertRaisesRegex(ValueError, "Preview"),
            ):
                transfer.import_csv(db, csv, review=token)
            self.assertEqual(history(db), before)
            transfer.import_csv(db, csv, review=token)
            self.assertEqual(journal.version(db, self.a.kind, self.a.id), (3, 0))
            self.assertEqual(
                db.execute(
                    "select action from sync_changes where id=? order by seq",
                    (self.a.id,),
                ).fetchall(),
                [("create",), ("delete",), ("recover",)],
            )
            journal.apply(
                db, [journal.Change(c.kind, c.id, None) for c in (self.a, self.b)]
            )
            with self.assertRaisesRegex(ValueError, "Preview"):
                transfer.import_csv(db, csv, review=token)

    def test_restore_epoch_and_physical_recovery(self):
        self.submit(self.a)
        before = self.state()
        with store.database() as db:
            payload = transfer.backup(db)
        with (
            patch.object(journal, "baseline", side_effect=RuntimeError("abort")),
            self.assertRaises(RuntimeError),
            store.database() as db,
        ):
            transfer.restore(db, payload, True)
        self.assertEqual(before, self.state())
        with store.database() as db:
            transfer.restore(db, payload, True)
            new = journal.scope(db)
            self.assertEqual(new[0], self.group.workspace[0])
            self.assertNotEqual(new[1], self.group.workspace[1])
            self.assertEqual(transfer.backup(db), payload)
            self.assertEqual(
                db.execute("select count(distinct epoch) from sync_changes").fetchone(),
                (2,),
            )
        with self.assertRaisesRegex(ValueError, "epoch"):
            self.submit(self.a)
        point = next((self.root / "recovery").iterdir())
        target = self.root / "rehearsal"
        recovery.restore_copy(point, target)
        with self.assertRaises(FileExistsError):
            recovery.restore_copy(point, target)
        with closing(sqlite3.connect(target / "tracker.sqlite3")) as copy:
            recovery.verify(copy, target, len(store.MIGRATIONS))
            self.assertEqual((domain.snapshot(copy), history(copy)), before)
        (point / "portable.json").write_bytes(b"bad")
        with self.assertRaisesRegex(RuntimeError, "checksum"):
            recovery.restore_copy(point, self.root / "corrupted")

    def test_edited_back_to_same_content_invalidates_preview_and_cascade_replays(self):
        from uuid import UUID

        with store.database() as db:
            subject = store.save(
                db,
                "subjects",
                {"id": journal.uid(), "code": "9709", "name": "Mathematics"},
            )["id"]
            component = store.save(
                db,
                "components",
                {
                    "id": journal.uid(),
                    "subject": subject,
                    "name": "C",
                    "stage": "AS",
                    "variant": "2",
                },
            )
            paper = store.save(
                db,
                "papers",
                {
                    "id": journal.uid(),
                    "component": component["id"],
                    "year": 2026,
                    "session": "May/Jun",
                },
            )
            attempt = store.save(
                db,
                "attempts",
                {"id": journal.uid(), "paper": paper["id"], "day": "2026-01-01"},
            )
            preview = store.paper_deletion(db, paper["id"])
            store.save(db, "attempts", {**attempt, "notes": "edit"})
            store.save(db, "attempts", attempt)
            now = store.paper_deletion(db, paper["id"])
            self.assertNotEqual(preview["revision"], now["revision"])
        main.delete_paper(UUID(paper["id"]), now["revision"])
        with store.database() as db:
            changes = db.execute(
                "select kind,transaction_id from sync_changes where action='delete' order by seq"
            ).fetchall()
            self.assertEqual([r[0] for r in changes], ["attempts", "papers"])
            self.assertEqual(len({r[1] for r in changes}), 1)
            replay = {}
            for k, key, doc in db.execute(
                "select kind,id,doc from sync_changes order by seq"
            ):
                if doc is None:
                    del replay[(k, key)]
                else:
                    replay[k, key] = json.loads(doc)
            self.assertEqual(
                replay,
                {
                    (k, r["id"]): r
                    for k, rows in domain.snapshot(db).items()
                    for r in rows
                },
            )


class Transfers(Isolated):
    def setUp(self):
        super().setUp()
        with store.database() as db:
            fixture(db)
        store.initialize()

    def test_portable_recovery_to_empty_workspace_with_shared_files(self):
        with store.database() as db:
            portable = transfer.backup(db)
            original_scope = journal.scope(db)
        with patch.object(store, "ROOT", self.root / "other"):
            store.initialize()
            with store.database() as db:
                before = journal.scope(db)
                transfer.restore(db, portable, True)
                self.assertNotEqual(before, journal.scope(db))
                self.assertNotEqual(original_scope[0], journal.scope(db)[0])
            store.initialize()
            with store.database() as db:
                self.assertEqual(transfer.backup(db), portable)
                self.assertEqual(len(portable["files"]), 1)
                self.assertEqual(len(domain.snapshot(db)["attachments"]), 3)

    def test_pdf_failure_preserves_references(self):
        with store.database() as db:
            old = transfer.backup(db)
            before = history(db)
        staging_handles = []

        def track_staging(*args, **kwargs):
            stream = make_staging(*args, **kwargs)
            staging_handles.append(stream)
            return stream

        def check_unlink(path, **kwargs):
            if path.name.startswith(".staging-"):
                self.assertTrue(staging_handles)
                self.assertTrue(staging_handles[-1].closed)
            return unlink(path, **kwargs)

        make_staging = recovery.tempfile.NamedTemporaryFile
        unlink = Path.unlink
        with (
            patch.object(
                recovery.tempfile, "NamedTemporaryFile", side_effect=track_staging
            ),
            patch.object(Path, "unlink", autospec=True, side_effect=check_unlink),
            patch("backend.recovery.os.fsync", side_effect=OSError("disk")),
            self.assertRaisesRegex(OSError, "^disk$"),
        ):
            transfer.put_blob(b"%PDF-new")
        self.assertFalse(list((self.root / "attachments").glob(".staging-*")))
        with (
            patch.object(transfer, "put_blob", side_effect=OSError("disk")),
            self.assertRaises(OSError),
            store.database() as db,
        ):
            transfer.restore(db, old, True)
        with store.database() as db:
            self.assertEqual(before, history(db))
            self.assertEqual(old, transfer.backup(db))

    def test_csv_group_partial_failure_parent_first_and_topic_links(self):
        with store.database() as db:
            content = transfer.export_csv(db)
            original = domain.snapshot(db)
        with patch.object(store, "ROOT", self.root / "target"):
            store.initialize()
            with store.database() as db:
                # Preserve only unchanged seed subjects in the destination.
                for row in domain.snapshot(db)["subjects"]:
                    if row["code"] == "9709":
                        store.save(db, "subjects", {**row, "name": "Edited"})
                original_history = history(db)
                db.execute("""create temp trigger fail before insert on attempts
                  begin select raise(abort,'injected'); end""")
                with self.assertRaises(sqlite3.IntegrityError):
                    transfer.import_csv(db, content)
                self.assertEqual(history(db), original_history)
                db.execute("drop trigger fail")
                stats = transfer.import_csv(db, content)
                self.assertEqual(domain.snapshot(db)["attempts"], original["attempts"])
                self.assertEqual(
                    db.execute(
                        "select count(*),count(distinct transaction_id) from sync_changes where action='create'"
                    ).fetchone(),
                    (stats["added"], 1),
                )
                recovery.verify(db, store.ROOT, len(store.MIGRATIONS))

    def test_mistake_resolution_and_threshold_cache_history(self):
        from backend import cambridge

        with store.database() as db:
            state = domain.snapshot(db)
            item = next(r for r in state["attempts"] if r["rows"])
            item["rows"][0]["resolved"] = False
            store.save(db, "attempts", item)
            self.assertEqual(journal.version(db, "attempts", item["id"]), (2, 0))
            paper = state["papers"][-1]["id"]
        with patch.object(
            cambridge,
            "retrieve",
            return_value={
                "source": "test",
                "provenance": "test",
                "verified": True,
                "bounds": {"A": 8},
            },
        ):
            result = cambridge.fetch(paper)
            self.assertEqual(result["status"], "fetched")
            self.assertEqual(cambridge.fetch(paper)["status"], "cached")
        with store.database() as db:
            self.assertEqual(
                journal.version(db, "thresholds", result["threshold"]["id"]), (1, 0)
            )
            self.assertEqual(
                db.execute(
                    "select count(*) from sync_changes where action!='baseline'"
                ).fetchone(),
                (2,),
            )
            recovery.verify(db, store.ROOT, len(store.MIGRATIONS))


class Phase8(Isolated):
    def test_upgrade_v2_v3_and_v4_recovery(self):
        for version in (2, 3):
            with (
                self.subTest(version=version),
                patch.object(store, "ROOT", self.root / str(version)),
            ):
                with patch.object(store, "MIGRATIONS", store.MIGRATIONS[:version]):
                    store.initialize()
                with store.database() as db:
                    key = journal.uid()
                    store.save(
                        db, "subjects", {"id": key, "name": "New", "code": "NEW"}
                    )
                    journal.apply(db, [journal.Change("subjects", key, None, 1)])
                    if version == 3:
                        db.execute(
                            "insert into sync_devices values (?,?,?,?,?,?,?,?)",
                            (
                                journal.uid(),
                                journal.uid(),
                                "fixture",
                                *journal.scope(db),
                                "hash",
                                1,
                                None,
                            ),
                        )
                    expected = recovery.history_digest(db, version)
                store.initialize()
                store.initialize()
                with store.database() as db:
                    self.assertEqual(expected, recovery.history_digest(db, version))
                    self.assertEqual((2, 1), journal.version(db, "subjects", key))
                    point = recovery.capture(db, store.ROOT)
                recovery.restore_copy(point, self.root / f"copy-{version}")

    def test_v4_migration_failure_preserves_v3(self):
        with patch.object(store, "MIGRATIONS", store.MIGRATIONS[:3]):
            store.initialize()
        with store.database() as db:
            expected = recovery.history_digest(db, 3)

        def abort(db):
            journal.delivery_schema(db)
            raise RuntimeError("injected")

        with (
            patch.object(store, "MIGRATIONS", (*store.MIGRATIONS[:3], abort)),
            self.assertRaisesRegex(RuntimeError, "injected"),
        ):
            store.initialize()
        with store.database() as db:
            self.assertEqual(expected, recovery.history_digest(db, 3))
            recovery.verify(db, self.root, 3)
        store.initialize()

    def test_source_receipts_replay_noop_and_atomic_failure(self):
        store.initialize()
        source = journal.uid()
        with store.database() as db:
            dataset, epoch = journal.scope(db)
        scope = {
            "dataset": dataset,
            "epoch": epoch,
            "environment": "dev",
            "protocol": 1,
            "deployment": "fixture",
            "endpoint": "https://fixture.invalid",
        }
        key = journal.uid()
        record = {"id": key, "name": "Fixture", "code": "ZZ"}
        op = {
            "operation": journal.uid(),
            "table": "subjects",
            "id": key,
            "action": "create",
            "baseRevision": 0,
            "document": record,
            "predecessor": None,
            "dependencies": [],
        }
        push = {"transaction": journal.uid(), "operations": [op], "review": None}
        with store.database() as db:
            [first] = journal.apply_push(db, scope, source, push)
            self.assertEqual(
                db.execute(
                    "select source from sync_changes where seq=?", (first["seq"],)
                ).fetchone(),
                (source,),
            )
        store.initialize()
        with store.database() as db:
            self.assertEqual([first], journal.apply_push(db, scope, source, push))
            mutation = dict(
                op, operation=journal.uid(), action="update", baseRevision=1
            )
            noop = dict(push, transaction=journal.uid(), operations=[mutation])
            [receipt] = journal.apply_push(db, scope, source, noop)
            self.assertIsNone(receipt["seq"])
            self.assertEqual(receipt["revision"], 1)
            self.assertEqual([receipt], journal.apply_push(db, scope, source, noop))
            with self.assertRaises(ValueError):
                journal.apply_push(
                    db, scope, source, dict(push, review={"changed": True})
                )
            with self.assertRaises(ValueError):
                journal.apply_push(db, scope, journal.uid(), push)
            expected = recovery.history_digest(db, 4)
            change = dict(
                mutation,
                operation=journal.uid(),
                document=dict(record, name="Uncommitted"),
            )
            stale = dict(mutation, operation=journal.uid(), baseRevision=0)
            with self.assertRaises(ValueError):
                journal.apply_push(
                    db,
                    scope,
                    source,
                    dict(push, transaction=journal.uid(), operations=[change, stale]),
                )
            self.assertEqual(expected, recovery.history_digest(db, 4))
            self.assertEqual(
                record,
                next(r for r in domain.snapshot(db)["subjects"] if r["id"] == key),
            )

    def test_shared_replay_receipt(self):
        fixture_path = Path(__file__).parent / "fixtures/phase8-replay.json"
        vector = json.loads(fixture_path.read_text(encoding="utf-8"))
        envelope = vector["request"]
        scope = envelope["scope"]
        with store.database() as db:
            domain.schema(db)
            journal.schema(db)
            db.execute(
                "insert into sync_dataset values (1,?,?,'dev',1)",
                (scope["dataset"], scope["epoch"]),
            )
        for _ in range(2):
            with store.database() as db:
                results = journal.apply_push(
                    db, scope, envelope["source"], envelope["payload"]
                )
                self.assertEqual(results, [vector["receipt"]])
                self.assertEqual(
                    db.execute("select count(*) from sync_changes").fetchone(), (1,)
                )

    def test_v4_physical_recovery_retains_hold_and_conflict(self):
        store.initialize()
        raw = b"%PDF-synthetic held file"
        with store.database() as db:
            digest = transfer.put_blob(raw)
            db.execute(
                "insert into sync_pdf_holds values (?,?,?,?,?,?,?,?)",
                (
                    *journal.scope(db),
                    journal.uid(),
                    journal.uid(),
                    journal.uid(),
                    digest,
                    "fixture.pdf",
                    "Mark scheme",
                ),
            )
            db.execute(
                "insert into sync_conflicts values (?,?,?,?,?,?,?,?)",
                (
                    *journal.scope(db),
                    journal.uid(),
                    journal.uid(),
                    1,
                    "0" * 64,
                    '{"fixture":"competing versions"}',
                    None,
                ),
            )
            self.assertEqual(recovery.portable(db, self.root)["files"], {})
            expected = recovery.history_digest(db, 4)
        with store.database() as db:
            point = recovery.capture(db, self.root)
        destination = self.root / "held-copy"
        recovery.restore_copy(point, destination)
        self.assertEqual(recovery.read_pdf(destination, digest), raw)
        with closing(sqlite3.connect(destination / "tracker.sqlite3")) as copy:
            self.assertEqual(recovery.history_digest(copy, 4), expected)
