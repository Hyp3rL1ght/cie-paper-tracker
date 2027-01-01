import json
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from . import domain, journal, onboarding, recovery, syllabus, workspace

snapshot = domain.snapshot

ROOT = Path(os.environ.get("TRACKER_DATA", "data")).resolve()


@contextmanager
def database(*, write=True):
    ROOT.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(ROOT / "tracker.sqlite3", timeout=20)
    try:
        db.execute("pragma foreign_keys=on")
        db.execute("pragma recursive_triggers=on")
        db.execute("begin immediate" if write else "begin")
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


def migrate_v2(db):
    journal.schema(db)
    db.execute(
        "insert into sync_dataset values (1,?,?,'dev',1)",
        (journal.uid(), journal.uid()),
    )
    journal.baseline(db)


MIGRATIONS = (
    domain.schema,
    migrate_v2,
    journal.registration_schema,
    journal.delivery_schema,
    syllabus.schema,
    onboarding.schema,
    syllabus.practical_schema,
    workspace.schema,
)


def protected_path(root):
    return root.resolve() in (Path("/data").resolve(), Path("data").resolve())


def initialize(*, desktop_migration=False):
    with database() as db:
        version = db.execute("pragma user_version").fetchone()[0]
        if version > len(MIGRATIONS) or version < 0:
            raise RuntimeError("Unsupported database version")
        if version == len(MIGRATIONS):
            recovery.verify(db, ROOT, version)
            # All blob publishers use this same write lock. Only remove our
            # interrupted staging files, never content-addressed originals.
            for name in ("attachments", "backups"):
                folder = ROOT / name
                if not folder.is_symlink():
                    for tmp in folder.glob(".staging-*"):
                        if tmp.is_file() and not tmp.is_symlink():
                            tmp.unlink()
            return
        if not version and db.execute("select 1 from sqlite_master").fetchone():
            raise RuntimeError(
                "Refusing to initialize a non-empty unversioned database"
            )
        if version:
            if protected_path(ROOT) and (
                not desktop_migration or ROOT == Path("/data").resolve()
            ):
                raise RuntimeError(
                    "Migration requires a disposable copy outside the live data path"
                )
            recovery.capture(db, ROOT)
        for target in range(version + 1, len(MIGRATIONS) + 1):
            before = recovery.verify(db, ROOT, target - 1) if target > 1 else None
            history = recovery.history_digest(db, target - 1)
            MIGRATIONS[target - 1](db)
            if target == 6 and version:
                onboarding.save(db, "existing")
            after = recovery.verify(db, ROOT, target)
            if history != recovery.history_digest(db, target - 1):
                raise RuntimeError("Migration changed sync history")
            if before is not None and before != after:
                raise RuntimeError("Migration changed study documents")
            db.execute(f"pragma user_version={target}")
        history = recovery.history_digest(db, len(MIGRATIONS))
    with database() as db:
        if (
            recovery.history_digest(db, len(MIGRATIONS)) != history
            or recovery.verify(db, ROOT, len(MIGRATIONS)) != after
        ):
            raise RuntimeError(
                "Post-migration verification failed. Preserve the recovery point."
            )


def save(db, kind, data):
    item = domain.document(kind, data)
    if (
        kind == "subjects"
        and db.execute("pragma user_version").fetchone()[0] >= 5
        and db.execute(
            """SELECT 1 FROM subjects WHERE id=? AND json_extract(doc,'$.code')<>?
            AND (EXISTS(SELECT 1 FROM syllabus_selections WHERE subject=subjects.id)
                 OR EXISTS(SELECT 1 FROM syllabus_links WHERE subject=subjects.id))""",
            (item["id"], item["code"]),
        ).fetchone()
    ):
        raise ValueError("Create a separate subject to use a different syllabus code.")
    change = journal.Change(kind, item["id"], item)
    return journal.apply(db, [change])[0]["document"]


PAPER_DEPENDENTS = ("attempts", "thresholds", "attachments")


def paper_deletion(db, paper):
    row = db.execute("select doc from papers where id=?", (paper,)).fetchone()
    if not row:
        return None
    dependents = {
        table: [
            raw
            for (raw,) in db.execute(
                f"select doc from {table} where parent=? order by id", (paper,)
            )
        ]
        for table in PAPER_DEPENDENTS
    }
    attempts = [json.loads(raw) for raw in dependents["attempts"]]
    rows = [question for attempt in attempts for question in attempt["rows"]]
    versions = [journal.scope(db), journal.version(db, "papers", paper)]
    for kind, documents in dependents.items():
        for doc in documents:
            versions.append(journal.version(db, kind, json.loads(doc)["id"]))
    return {
        "revision": journal.digest([row[0], dependents, versions]),
        "completed": sum(a["status"] == "Completed" for a in attempts),
        "drafts": sum(a["status"] == "Draft" for a in attempts),
        "questions": len(rows),
        "mistakes": sum(bool(r["note"] or r["category"]) for r in rows),
        "thresholds": len(dependents["thresholds"]),
        "attachments": len(dependents["attachments"]),
    }
