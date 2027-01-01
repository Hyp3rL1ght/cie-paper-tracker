import csv
import hashlib
import hmac
import io
import json
import logging
import secrets
import time
from uuid import uuid4

from . import domain, journal, onboarding, recovery, store, syllabus, workspace
from .models import MODELS

HEADER = ["table", "id", "record_json"]
csv.field_size_limit(8_000_000)


def export_csv(db):
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(HEADER)
    for table, records in store.snapshot(db).items():
        if table != "attachments":
            writer.writerows(
                (table, r["id"], json.dumps(r, ensure_ascii=False)) for r in records
            )
    return output.getvalue()


# Ephemeral server secret. Restart invalidates reviews and requires a fresh preview.
_REVIEW_KEY = secrets.token_bytes(32)
REVIEW_SECONDS = 300


def _proof(db, content, candidates, expires):
    raw = journal.canonical([journal.scope(db), content, candidates, expires])
    return hmac.digest(_REVIEW_KEY, raw.encode(), "sha256").hex()


def import_csv(db, content, *, preview=False, review=None):
    # Include any UTF-8 BOM in the signed contents.
    reader_content = content.removeprefix("\ufeff")

    reader = csv.DictReader(io.StringIO(reader_content), strict=True)
    if reader.fieldnames != HEADER:
        raise ValueError("Expected columns table,id,record_json")
    groups = {k: [] for k in MODELS}
    for line, row in enumerate(reader, 2):
        k = row["table"]
        if k not in groups or k == "attachments":
            raise ValueError(f"Invalid table on row {line}")
        if None in row or not row["id"] or not row["record_json"]:
            raise ValueError(f"Missing or extra columns on row {line}")
        record = json.loads(row["record_json"])
        if not isinstance(record, dict) or record.get("id") != row["id"]:
            raise ValueError(f"ID mismatch on row {line}")
        groups[k].append(record)
    changes = []
    candidates = []
    seen = {}
    skipped = 0
    for kind, records in groups.items():
        for record in records:
            item = domain.document(kind, record)
            key = item["id"]
            pair = (kind, key)
            row = db.execute(f"SELECT doc FROM {kind} WHERE id=?", (key,)).fetchone()
            old = domain.document(kind, json.loads(row[0])) if row else seen.get(pair)
            if old:
                if old != item:
                    raise ValueError(f"Conflicting {kind} record {key}")
                skipped += 1
                continue
            rev, deleted = journal.version(db, kind, key)
            if deleted:
                candidates.append((kind, key, rev))
            seen[pair] = item
            changes.append(journal.Change(kind, key, item, expected=rev))
    stats = {"added": len(changes), "skipped": skipped}
    token = None
    if review and not preview and not candidates:
        raise ValueError("CSV recovery changed. Preview again.")
    if candidates:
        stats["recoveries"] = len(candidates)
        if preview:
            expires = int(time.time()) + REVIEW_SECONDS
            token = f"{expires}." + _proof(db, content, candidates, expires)
        else:
            expiry, _, proof = (review or "").partition(".")
            if (
                not expiry.isascii()
                or not expiry.isdigit()
                or len(expiry) > 12
                or int(expiry) <= time.time()
                or not proof.isascii()
                or not hmac.compare_digest(
                    proof, _proof(db, content, candidates, int(expiry))
                )
            ):
                raise ValueError(
                    "Preview this CSV again before confirming recovery of deleted records"
                )
    if preview:
        db.execute("SAVEPOINT csv_preview")
    journal.apply(db, changes, recover=set(candidates))
    if preview:
        db.execute("ROLLBACK TO csv_preview")
        db.execute("RELEASE csv_preview")
        return stats, token
    return stats


def put_blob(content):
    digest = hashlib.sha256(content).hexdigest()
    folder = store.ROOT / "attachments"
    if folder.is_symlink():
        raise ValueError("Invalid PDF location")
    folder.mkdir(exist_ok=True)
    recovery.sync_dir(store.ROOT)
    path = folder / digest
    recovery.validate_pdf(content, digest)
    if not path.exists():
        recovery.write_file(path, content)
    else:
        recovery.read_pdf(store.ROOT, digest)
        # A previous attempt may have published the name before its flush failed.
        recovery.sync_dir(folder)
    return digest


def release_unused(digests):
    if not digests:
        return
    # Recheck under the write lock in case another upload reused this file.
    with store.database() as db:
        holds = db.execute("pragma user_version").fetchone()[0] >= 4
        for digest in set(digests):
            if (
                holds
                and db.execute(
                    "select 1 from sync_pdf_holds where digest=? limit 1", (digest,)
                ).fetchone()
            ):
                continue
            if not db.execute(
                "select 1 from attachments where json_extract(doc,'$.digest')=? limit 1",
                (digest,),
            ).fetchone():
                try:
                    (store.ROOT / "attachments" / digest).unlink(missing_ok=True)
                except OSError:
                    logging.getLogger(__name__).exception(
                        "Could not remove an unreferenced PDF"
                    )


def backup(db):
    return recovery.portable(db, store.ROOT)


def restore(db, payload, apply):
    tables, verified = recovery.stage(payload)
    if apply:
        point = recovery.capture(db, store.ROOT)
        folder = store.ROOT / "backups"
        folder.mkdir(exist_ok=True)
        recovery.sync_dir(store.ROOT)
        recovery.write_file(
            folder / f"pre-restore-{uuid4().hex}.json",
            (point / "portable.json").read_bytes(),
        )
        for content in verified.values():
            put_blob(content)
        # Replacing history is one epoch switch, not a succession of user deletes.
        for kind in reversed(MODELS):
            db.execute(f"DELETE FROM {kind}")
        for kind, items in tables.items():
            for item in items:
                domain.insert(db, kind, item)
        if "syllabus" in payload:
            syllabus.restore_metadata(db, payload["syllabus"])
        version = db.execute("pragma user_version").fetchone()[0]
        if version >= 6:
            metadata = payload.get("onboarding", {"status": "existing", "subjects": []})
            onboarding.save(db, metadata["status"], metadata["subjects"])
        if version >= 7:
            syllabus.restore_disabled_practicals(
                db, payload.get("disabledPracticals", [])
            )
        if version >= 8:
            workspace.save_name(db, payload.get("workspaceName"))
        if version >= 3:
            journal.revoke(db)
        db.execute("UPDATE sync_dataset SET epoch=?", (journal.uid(),))
        journal.baseline(db)
        recovery.verify(db, store.ROOT, db.execute("pragma user_version").fetchone()[0])
    return {"records": sum(map(len, tables.values())), "attachments": len(verified)}


THRESHOLD_COLUMNS = [
    "syllabus",
    "year",
    "session",
    "component",
    "variant",
    "source",
    "provenance",
    "verified",
    *"ABCDE",
]


def import_thresholds(db, content):
    reader = csv.DictReader(io.StringIO(content), strict=True)
    if reader.fieldnames != THRESHOLD_COLUMNS:
        raise ValueError("Expected columns " + ",".join(THRESHOLD_COLUMNS))
    pending = {}
    skipped = 0
    for line, fields in enumerate(reader, 2):
        if None in fields or None in fields.values():
            raise ValueError(f"Missing or extra columns on row {line}")
        row = {k: v.strip() for k, v in fields.items()}
        paper = db.execute(
            """
            select p.id from papers p join components c on p.parent=c.id join subjects s on c.parent=s.id
            where json_extract(s.doc,'$.code')=? and json_extract(p.doc,'$.year')=?
            and json_extract(p.doc,'$.session')=? and json_extract(c.doc,'$.name')=?
            and json_extract(c.doc,'$.variant')=?
        """,
            (
                row["syllabus"],
                int(row["year"]),
                row["session"],
                row["component"],
                row["variant"],
            ),
        ).fetchone()
        if not paper or row["verified"].lower() not in ("true", "false"):
            raise ValueError(
                f"Row {line} needs an exact library paper and true/false verification"
            )
        old = db.execute("select doc from thresholds where parent=?", paper).fetchone()
        old = json.loads(old[0]) if old else pending.get(paper[0])
        record = {
            "id": old["id"] if old else str(uuid4()),
            "paper": paper[0],
            "source": row["source"],
            "provenance": row["provenance"],
            "verified": row["verified"].lower() == "true",
            "bounds": {g: float(row[g]) for g in "ABCDE" if row[g]},
            "maximum": None,
        }
        if old and MODELS["thresholds"].model_validate(record) != MODELS[
            "thresholds"
        ].model_validate(old):
            raise ValueError(
                f"Conflicting boundaries on row {line}. Edit the existing threshold set."
            )
        if old:
            skipped += 1
        else:
            pending[paper[0]] = record
    journal.apply(
        db,
        [journal.Change("thresholds", item["id"], item) for item in pending.values()],
    )
    return {"added": len(pending), "skipped": skipped}
