"""Offline verification and recovery points. Never replace the source database."""

import base64
import hashlib
import json
import os
import re
import shutil
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

from . import domain, journal
from .models import MODELS

PDF_LIMIT = 20 * 1024 * 1024


def validate_pdf(raw, digest):
    if (
        len(raw) > PDF_LIMIT
        or not raw.startswith(b"%PDF-")
        or hashlib.sha256(raw).hexdigest() != digest
    ):
        raise ValueError("Missing or invalid PDF data")


def read_pdf(root, digest):
    if not re.fullmatch("[0-9a-f]{64}", digest) or (root / "attachments").is_symlink():
        raise ValueError("Invalid PDF location")
    path = root / "attachments" / digest
    if path.is_symlink() or path.stat().st_size > PDF_LIMIT:
        raise ValueError("Invalid attachment file")
    raw = path.read_bytes()
    validate_pdf(raw, digest)
    return raw


def portable(db, root):
    tables = domain.snapshot(db)
    hashes = {a["digest"] for a in tables["attachments"]}
    return {
        "format": "cie-backup-v1",
        "tables": tables,
        "files": {h: base64.b64encode(read_pdf(root, h)).decode() for h in hashes},
    }


def stage(payload):
    if (
        not isinstance(payload, dict)
        or payload.get("format") != "cie-backup-v1"
        or not isinstance(payload.get("tables"), dict)
        or set(payload["tables"]) != set(MODELS)
    ):
        raise ValueError("Invalid backup format or missing tables")
    tables = payload["tables"]
    files = payload.get("files", {})
    if not isinstance(files, dict) or not all(
        isinstance(v, list) for v in tables.values()
    ):
        raise ValueError("Invalid backup contents")
    verified = {}
    with closing(sqlite3.connect(":memory:")) as temp:
        temp.execute("pragma foreign_keys=on")
        domain.schema(temp)
        for k in MODELS:
            for row in tables[k]:
                obj = domain.insert(temp, k, row)
                if k == "attachments":
                    h = obj["digest"]
                    if h in verified:
                        continue
                    if not isinstance(files.get(h), str):
                        raise ValueError("Missing PDF data")
                    raw = base64.b64decode(files[h], validate=True)
                    validate_pdf(raw, h)
                    verified[h] = raw
        if set(verified) != set(files):
            raise ValueError("Backup contains unreferenced attachments")
        return domain.snapshot(temp), verified


def check_schema(db, version):
    def objects(conn):
        return dict(
            conn.execute(
                "select name,sql from sqlite_master where name not like 'sqlite_%'"
            )
        )

    with closing(sqlite3.connect(":memory:")) as reference:
        domain.schema(reference)
        if version >= 2:
            journal.schema(reference)
        if version == 3:
            journal.registration_schema(reference)
        if objects(reference) != objects(db):
            raise RuntimeError(
                "Unexpected tracker schema. Check version and recovery copy."
            )


def verify(db, root, version):
    check_schema(db, version)
    if (
        db.execute("pragma integrity_check").fetchall() != [("ok",)]
        or db.execute("pragma foreign_key_check").fetchone()
    ):
        raise RuntimeError("SQLite integrity or relationship failure")
    manifest = {}
    for kind in MODELS:
        records = {}
        for key, raw in db.execute(f"SELECT id,doc FROM {kind} ORDER BY rowid"):
            item = domain.document(kind, json.loads(raw))
            if key != item["id"]:
                raise ValueError("Mismatched record UUID")
            domain.check_topics(db, kind, item)
            if kind == "attachments":
                read_pdf(root, item["digest"])
            parent = item[domain.LINKS[kind][0]] if kind in domain.LINKS else None
            records[key] = {
                "raw": hashlib.sha256(raw.encode()).hexdigest(),
                "canonical": journal.digest(item),
                "parent": parent,
                "pdf": item.get("digest"),
                "topics": [r["topic"] for r in item.get("rows", [])],
            }
        manifest[kind] = records
    if version >= 2:
        verify_history(db, manifest)
    return manifest


def verify_history(db, manifest):
    if db.execute("select environment,protocol from sync_dataset").fetchall() != [
        ("dev", 1)
    ]:
        raise RuntimeError("Unexpected dataset or environment")
    scope = journal.scope(db)
    live = set()
    for kind, key, rev, deleted, parent, seq, digest in db.execute(
        """SELECT kind,id,revision,deleted,parent,last_seq,doc_hash
            FROM sync_records WHERE dataset=? AND epoch=?""",
        scope,
    ):
        if not deleted:
            live.add((kind, key))
            item = manifest.get(kind, {}).get(key)
            if not item or (item["canonical"], item["parent"]) != (digest, parent):
                raise RuntimeError("Domain record and revision disagree")
    if live != {(kind, key) for kind, records in manifest.items() for key in records}:
        raise RuntimeError("Missing live record metadata")
    mismatch = db.execute("""SELECT 1 FROM sync_records r JOIN sync_changes c ON r.last_seq=c.seq
        WHERE (r.dataset,r.epoch,r.kind,r.id,r.revision,r.source,r.deleted) !=
              (c.dataset,c.epoch,c.kind,c.id,c.revision,c.source,c.action='delete') LIMIT 1""").fetchone()
    gap = db.execute("""SELECT 1 FROM sync_changes c LEFT JOIN sync_records r
        USING(dataset,epoch,kind,id) GROUP BY c.dataset,c.epoch,c.kind,c.id
        HAVING r.revision IS NULL OR count(*)!=r.revision OR max(c.revision)!=r.revision
        OR max(c.seq)!=r.last_seq LIMIT 1""").fetchone()
    incorrect_receipt = db.execute("""SELECT 1 FROM sync_changes c JOIN sync_operations o
        USING(dataset,epoch,source,operation_id)
        WHERE c.transaction_id!=o.transaction_id
        OR json_extract(o.outcome,'$.seq') IS NOT c.seq
        OR json_extract(o.outcome,'$.revision') IS NOT c.revision LIMIT 1""").fetchone()
    for raw, expected in db.execute("""SELECT c.doc,r.doc_hash FROM sync_changes c
            JOIN sync_records r ON r.last_seq=c.seq"""):
        if journal.digest(json.loads(raw) if raw else None) != expected:
            raise RuntimeError("Journal document hash mismatch")
    if mismatch or gap or incorrect_receipt:
        raise RuntimeError("Broken journal or record sequence")


def sync_dir(directory):
    fd = os.open(directory, os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def write_file(path, data):
    with tempfile.NamedTemporaryFile(
        dir=path.parent, prefix=".staging-", delete=False
    ) as stream:
        tmp = Path(stream.name)
        try:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
            if tmp.read_bytes() != data:
                raise OSError("Staging verification failed")
            tmp.replace(path)
            sync_dir(path.parent)
        finally:
            tmp.unlink(missing_ok=True)


def capture(db, root):
    """Caller holds BEGIN IMMEDIATE. Backup via a separate read-only connection."""
    version = db.execute("pragma user_version").fetchone()[0]
    if version not in (1, 2, 3) or not db.in_transaction:
        raise RuntimeError("Backup requires a locked tracker database")
    original = verify(db, root, version)
    database = root / "tracker.sqlite3"
    size = database.stat().st_size
    files = sum(
        p.stat().st_size
        for part in ("attachments", "backups")
        for p in (root / part).rglob("*")
        if p.is_file()
    )
    for name in ("attachments", "backups", "recovery"):
        path = root / name
        if path.is_symlink() or (
            name != "recovery" and any(p.is_symlink() for p in path.rglob("*"))
        ):
            raise ValueError("Refusing symlink in recovery source")
    if shutil.disk_usage(root).free < 6 * size + 3 * files:
        raise OSError("Insufficient space for verified recovery and migration")
    folder = root / "recovery"
    folder.mkdir(mode=0o700, exist_ok=True)
    dest = folder / journal.uid()
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        output = Path(tmp)
        with (
            closing(
                sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)
            ) as src,
            closing(sqlite3.connect(output / database.name)) as dst,
        ):
            src.backup(dst)
            for name in ("attachments", "backups"):
                if (root / name).exists():
                    shutil.copytree(root / name, output / name)
            if verify(dst, output, version) != original or domain.snapshot(
                dst
            ) != domain.snapshot(db):
                raise RuntimeError("Physical backup verification failed")
        payload = portable(db, root)
        write_file(output / "portable.json", json.dumps(payload).encode())
        tables, _ = stage(json.loads((output / "portable.json").read_bytes()))
        if tables != {
            k: [domain.document(k, r) for r in rows]
            for k, rows in payload["tables"].items()
        }:
            raise RuntimeError("Portable backup verification failed")
        for name in ("attachments", "backups"):
            if file_hashes(root / name) != file_hashes(output / name):
                raise RuntimeError("Archive copy verification failed")
        manifest = {
            "version": version,
            "records": original,
            "counts": {k: len(v) for k, v in original.items()},
            "scope": journal.scope(db) if version >= 2 else None,
            "files": file_hashes(output),
        }
        write_file(output / "manifest.json", json.dumps(manifest).encode())
        output.rename(dest)
        sync_dir(folder)
    return dest


def file_hashes(folder):
    hashes = {}
    for path in folder.rglob("*"):
        if path.is_symlink():
            raise ValueError("Unexpected link in recovery files")
        if path.is_file():
            with path.open("rb") as stream:
                hashes[str(path.relative_to(folder))] = hashlib.file_digest(
                    stream, "sha256"
                ).hexdigest()
    return hashes


def restore_copy(point, destination):
    """Rehearse offline recovery into a new directory. Never overwrite a workspace."""
    manifest = json.loads((point / "manifest.json").read_bytes())
    hashes = file_hashes(point)
    hashes.pop("manifest.json")
    if hashes != manifest["files"]:
        raise RuntimeError("Recovery checksum mismatch")
    destination.mkdir(mode=0o700, exist_ok=False)
    shutil.copy2(point / "tracker.sqlite3", destination / "tracker.sqlite3")
    for name in ("attachments", "backups"):
        if (point / name).exists():
            shutil.copytree(point / name, destination / name)
    if file_hashes(destination) != {
        k: v for k, v in hashes.items() if k != "portable.json"
    }:
        raise RuntimeError("Recovery copy mismatch")
    with closing(
        sqlite3.connect(
            (destination / "tracker.sqlite3").resolve().as_uri() + "?mode=ro", uri=True
        )
    ) as db:
        version = db.execute("pragma user_version").fetchone()[0]
        if (
            version != manifest["version"]
            or verify(db, destination, version) != manifest["records"]
        ):
            raise RuntimeError("Recovered database failed verification")
