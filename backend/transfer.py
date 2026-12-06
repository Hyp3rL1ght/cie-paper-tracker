import base64
import csv
import hashlib
import io
import json
import logging
from uuid import UUID, uuid4

from . import store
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


def import_csv(db, content):
    reader = csv.DictReader(io.StringIO(content), strict=True)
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
    added = skipped = 0
    for k, records in groups.items():
        for r in records:
            old = db.execute(
                f"select doc from {k} where id=?", (str(UUID(r["id"])),)
            ).fetchone()
            if old:
                model = MODELS[k]
                if model.model_validate_json(old[0]) != model.model_validate(r):
                    raise ValueError(f"Conflicting {k} record {r['id']}")
                skipped += 1
            else:
                store.save(db, k, r)
                added += 1
    return {"added": added, "skipped": skipped}


def put_blob(content):
    digest = hashlib.sha256(content).hexdigest()
    folder = store.ROOT / "attachments"
    folder.mkdir(exist_ok=True)
    path = folder / digest
    if not path.exists():
        temp = folder / uuid4().hex
        temp.write_bytes(content)
        temp.replace(path)
    return digest


def release_unused(digests):
    if not digests:
        return
    # Recheck under the write lock in case another upload reused this file.
    with store.database() as db:
        for digest in set(digests):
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
    tables = store.snapshot(db)
    blobs = {a["digest"] for a in tables["attachments"]}
    return {
        "format": "cie-backup-v1",
        "tables": tables,
        "files": {
            h: base64.b64encode((store.ROOT / "attachments" / h).read_bytes()).decode()
            for h in blobs
        },
    }


def restore(db, payload, apply):
    if (
        not isinstance(payload, dict)
        or payload.get("format") != "cie-backup-v1"
        or not isinstance(payload.get("tables"), dict)
        or set(payload["tables"]) != set(MODELS)
    ):
        raise ValueError("Invalid backup format or missing tables")
    tables = payload["tables"]
    files = payload.get("files", {})
    verified = {}
    if not isinstance(files, dict) or not all(
        isinstance(v, list) for v in tables.values()
    ):
        raise ValueError("Invalid backup contents")
    previous = backup(db) if apply else None
    for k in reversed(MODELS):
        db.execute(f"delete from {k}")
    for k in MODELS:
        seen = set()
        for r in tables[k]:
            obj = store.save(db, k, r)
            if obj["id"] in seen:
                raise ValueError("Duplicate backup identity")
            seen.add(obj["id"])
            if k == "attachments":
                h = obj["digest"]
                encoded = files.get(h)
                if not isinstance(encoded, str):
                    raise ValueError("Missing PDF data")
                raw = base64.b64decode(encoded, validate=True)
                if not raw.startswith(b"%PDF-") or hashlib.sha256(raw).hexdigest() != h:
                    raise ValueError("Missing or invalid PDF data")
                verified[h] = raw
    if set(files) != set(verified):
        raise ValueError("Backup contains unreferenced attachments")
    if apply:
        folder = store.ROOT / "backups"
        folder.mkdir(exist_ok=True)
        archive = folder / f"pre-restore-{uuid4().hex}.json"
        temporary = archive.with_suffix(".tmp")
        temporary.write_text(json.dumps(previous), encoding="utf-8")
        temporary.replace(archive)
        for raw in verified.values():
            put_blob(raw)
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
    added = skipped = 0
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
        old = json.loads(old[0]) if old else None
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
            store.save(db, "thresholds", record)
            added += 1
    return {"added": added, "skipped": skipped}
