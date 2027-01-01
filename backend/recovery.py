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

from . import domain, journal, onboarding, syllabus, sync_contract, workspace
from .models import MODELS

PDF_LIMIT = 20 * 1024 * 1024
WORKSPACE_DB = "tracker.sqlite3"
COPY_MARKER = ".migration-in-progress"


def sqlite_sidecars(root):
    return [
        path
        for suffix in ("-wal", "-shm", "-journal")
        if (path := root / (WORKSPACE_DB + suffix)).exists() or path.is_symlink()
    ]


def offline_schema(root):
    """Read the main database without creating a journal or shared-memory file."""
    database = root / WORKSPACE_DB
    if not database.is_file() or database.is_symlink():
        raise ValueError(f"Expected a regular {WORKSPACE_DB} in {root}.")
    if sqlite_sidecars(root):
        raise ValueError(
            "SQLite sidecar files are present. Stop all tracker servers using this "
            "workspace cleanly and retry. Keep the sidecar files with the database."
        )
    with closing(
        sqlite3.connect(database.as_uri() + "?mode=ro&immutable=1", uri=True)
    ) as db:
        return db.execute("pragma user_version").fetchone()[0]


def workspace_hashes(root):
    database = root / WORKSPACE_DB
    if not database.is_file() or database.is_symlink():
        raise ValueError(f"Expected a regular {WORKSPACE_DB} in {root}.")
    with database.open("rb") as stream:
        hashes = {WORKSPACE_DB: hashlib.file_digest(stream, "sha256").hexdigest()}
    for name in ("attachments", "backups", "recovery"):
        folder = root / name
        if folder.is_symlink() or folder.is_junction():
            raise ValueError(f"Refusing a linked workspace directory: {folder}")
        if folder.exists():
            if not folder.is_dir():
                raise ValueError(f"Expected a workspace directory: {folder}")
            hashes.update(
                {
                    f"{name}/{path}": digest
                    for path, digest in file_hashes(folder).items()
                }
            )
    return hashes


def copy_offline_workspace(source, destination):
    """Make a verified copy of a stopped workspace without opening it for writing."""
    if (
        source == destination
        or source in destination.parents
        or destination in source.parents
    ):
        raise ValueError("Choose a new directory outside the source workspace.")
    offline_schema(source)
    original = workspace_hashes(source)
    destination.mkdir(mode=0o700)
    write_file(destination / COPY_MARKER, b"Incomplete desktop workspace migration\n")
    shutil.copy2(
        source / WORKSPACE_DB, destination / WORKSPACE_DB, follow_symlinks=False
    )
    for name in ("attachments", "backups", "recovery"):
        if (source / name).is_dir():
            shutil.copytree(source / name, destination / name, symlinks=True)
    if (
        workspace_hashes(destination) != original
        or workspace_hashes(source) != original
        or sqlite_sidecars(source)
    ):
        raise RuntimeError(
            "Source changed during copying. Stop the tracker and retry with a new destination."
        )
    sync_tree(destination)
    sync_dir(destination.parent)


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


def recover_held_pdf(db, root, digest, destination):
    """Extract a verified hold to a new private file in an operator-owned directory."""
    if not db.execute(
        "SELECT 1 FROM sync_pdf_holds WHERE digest=? LIMIT 1", (digest,)
    ).fetchone():
        raise ValueError("No PDF hold for this digest")
    raw = read_pdf(root, digest)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    fd = os.open(destination, flags, 0o600)
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(raw)
            out.flush()
            os.fsync(out.fileno())
        validate_pdf(destination.read_bytes(), digest)
        sync_dir(destination.parent)
    except BaseException:
        destination.unlink(missing_ok=True)
        raise


def portable(db, root):
    tables = domain.snapshot(db)
    hashes = {a["digest"] for a in tables["attachments"]}
    payload = {
        "format": "cie-backup-v1",
        "tables": tables,
        "files": {h: base64.b64encode(read_pdf(root, h)).decode() for h in hashes},
    }
    if db.execute("pragma user_version").fetchone()[0] >= 5:
        catalogue = syllabus.metadata(db)
        if any(catalogue.values()):
            payload.update(format="cie-backup-v2", syllabus=catalogue)
    if db.execute("pragma user_version").fetchone()[0] >= 6:
        status = onboarding.status(db)
        if status != "existing":
            payload["onboarding"] = onboarding.metadata(db)
    if db.execute("pragma user_version").fetchone()[0] >= 7 and (
        disabled := syllabus.disabled_practicals(db)
    ):
        payload["disabledPracticals"] = disabled
    if db.execute("pragma user_version").fetchone()[0] >= 8 and (
        name := workspace.name(db)
    ):
        payload["workspaceName"] = name
    return payload


def stage(payload):
    if (
        not isinstance(payload, dict)
        or payload.get("format") not in ("cie-backup-v1", "cie-backup-v2")
        or ("syllabus" in payload) != (payload.get("format") == "cie-backup-v2")
        or not isinstance(payload.get("tables"), dict)
        or set(payload["tables"]) != set(MODELS)
    ):
        raise ValueError("Invalid backup format or missing tables")
    if "onboarding" in payload:
        onboarding.validate_backup(payload["onboarding"])
    if "workspaceName" in payload:
        workspace.validate_name(payload["workspaceName"])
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
        if "syllabus" in payload:
            syllabus.schema(temp)
            syllabus.restore_metadata(temp, payload["syllabus"])
        if "disabledPracticals" in payload:
            syllabus.practical_schema(temp)
            syllabus.restore_disabled_practicals(temp, payload["disabledPracticals"])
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
        if version >= 3:
            journal.registration_schema(reference)
        if version >= 4:
            journal.delivery_schema(reference)
        if version >= 5:
            syllabus.schema(reference)
        if version >= 6:
            onboarding.schema(reference)
        if version >= 7:
            syllabus.practical_schema(reference)
        if version >= 8:
            workspace.schema(reference)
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
    if version >= 4:
        for (digest,) in db.execute("select distinct digest from sync_pdf_holds"):
            read_pdf(root, digest)
        for dataset, epoch, source, key, fingerprint in db.execute(
            "select dataset,epoch,source,conflict,fingerprint from sync_conflicts"
        ):
            for value in (dataset, epoch, source, key):
                sync_contract.identifier(value)
            if not re.fullmatch("[0-9a-f]{64}", fingerprint):
                raise RuntimeError("Invalid conflict fingerprint")
    return manifest


def history_digest(db, version):
    digest = hashlib.sha256()
    tables = []
    if version >= 2:
        tables.extend(
            ("sync_dataset", "sync_records", "sync_changes", "sync_operations")
        )
    if version >= 3:
        tables.extend(("sync_devices", "sync_pairing"))
    if version >= 4:
        tables.extend(("sync_conflicts", "sync_pdf_holds"))
    for t in tables:
        digest.update(t.encode())
        columns = ",".join(
            str(i + 1) for i, _ in enumerate(db.execute(f"pragma table_xinfo({t})"))
        )
        for row in db.execute(f"select * from {t} order by {columns}"):
            digest.update(journal.canonical(row).encode())
    return digest.hexdigest()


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
    # Device receipts use the new result contract. Legacy desktop and baseline
    # results intentionally retain their existing field names and encoding.
    device_receipt_error = db.execute("""SELECT 1 FROM sync_operations o
        LEFT JOIN sync_changes c USING(dataset,epoch,source,operation_id)
        WHERE o.source!='laptop' AND (
          json_extract(o.outcome,'$.source') IS NOT o.source
          OR json_extract(o.outcome,'$.transaction') IS NOT o.transaction_id
          OR json_extract(o.outcome,'$.operation') IS NOT o.operation_id
          OR json_type(o.outcome,'$.revision') IS NOT 'integer'
          OR json_extract(o.outcome,'$.revision')<=0
          OR json_type(o.outcome,'$.document') IS NULL
          OR (c.seq IS NULL AND json_type(o.outcome,'$.seq') IS NOT 'null')
          OR (c.seq IS NOT NULL AND (
            json_extract(o.outcome,'$.table') IS NOT c.kind
            OR json_extract(o.outcome,'$.id') IS NOT c.id
            OR o.outcome -> '$.document' IS NOT coalesce(c.doc,'null')
          ))
          OR json_extract(o.outcome,'$.fingerprint') IS NOT o.payload_hash
        ) LIMIT 1""").fetchone()
    split_receipts = db.execute("""SELECT 1 FROM sync_operations WHERE source!='laptop'
        GROUP BY dataset,epoch,source,transaction_id HAVING count(DISTINCT payload_hash)!=1
        LIMIT 1""").fetchone()
    if mismatch or gap or incorrect_receipt or device_receipt_error or split_receipts:
        raise RuntimeError("Broken journal or record sequence")


def sync_dir(directory):
    if os.name == "nt":
        sync_windows_directory(directory)
        return
    fd = os.open(directory, os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def sync_windows_directory(directory):
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    open_directory = kernel.CreateFileW
    open_directory.argtypes = (
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.LPVOID,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    )
    open_directory.restype = wintypes.HANDLE
    for operation in (kernel.FlushFileBuffers, kernel.CloseHandle):
        operation.argtypes = (wintypes.HANDLE,)
        operation.restype = wintypes.BOOL

    # GENERIC_WRITE, share read/write/delete, OPEN_EXISTING, BACKUP_SEMANTICS.
    handle = open_directory(
        os.fspath(directory), 0x40000000, 7, None, 3, 0x02000000, None
    )
    if handle == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(
            ctypes.get_last_error(), f"Cannot open directory for flush: {directory}"
        )
    flush_error = 0
    try:
        if not kernel.FlushFileBuffers(handle):
            flush_error = ctypes.get_last_error()
            raise ctypes.WinError(flush_error, f"Cannot flush directory: {directory}")
    finally:
        if not kernel.CloseHandle(handle) and not flush_error:
            raise ctypes.WinError(
                ctypes.get_last_error(), f"Cannot close directory handle: {directory}"
            )


def sync_tree(root):
    """Flush a private copied tree from the files up before publishing it."""
    for folder, _, files in root.walk(top_down=False, on_error=_raise_walk_error):
        for name in files:
            with (folder / name).open("r+b") as stream:
                os.fsync(stream.fileno())
        sync_dir(folder)


def _raise_walk_error(error):
    raise error


def write_file(path, data):
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(
            dir=path.parent, prefix=".staging-", delete=False
        ) as staging:
            tmp = Path(staging.name)
            staging.write(data)
            staging.flush()
            os.fsync(staging.fileno())
        if tmp.read_bytes() != data:
            raise OSError("Staging verification failed")
        tmp.replace(path)
        sync_dir(path.parent)
    finally:
        # Windows cannot unlink this file while the staging handle is open.
        if tmp is not None:
            tmp.unlink(missing_ok=True)


def capture(db, root):
    """Caller holds BEGIN IMMEDIATE. Backup via a separate read-only connection."""
    version = db.execute("pragma user_version").fetchone()[0]
    if version not in (1, 2, 3, 4, 5, 6, 7, 8) or not db.in_transaction:
        raise RuntimeError("Backup requires a locked tracker database")
    original = verify(db, root, version)
    history = history_digest(db, version)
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
    sync_dir(root)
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
            if history_digest(dst, version) != history:
                raise RuntimeError("Physical history backup verification failed")
            if verify(dst, output, version) != original or domain.snapshot(
                dst
            ) != domain.snapshot(db):
                raise RuntimeError("Physical backup verification failed")
            if version >= 5 and syllabus.metadata(dst) != syllabus.metadata(db):
                raise RuntimeError("Physical syllabus backup verification failed")
            if version >= 6 and onboarding.metadata(dst) != onboarding.metadata(db):
                raise RuntimeError(
                    "Physical workspace setup backup verification failed"
                )
            if version >= 7 and syllabus.disabled_practicals(
                dst
            ) != syllabus.disabled_practicals(db):
                raise RuntimeError(
                    "Physical practical preferences backup verification failed"
                )
            if version >= 8 and workspace.name(dst) != workspace.name(db):
                raise RuntimeError("Physical workspace name backup verification failed")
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
            "history": history,
            "counts": {k: len(v) for k, v in original.items()},
            "scope": journal.scope(db) if version >= 2 else None,
            "files": file_hashes(output),
        }
        write_file(output / "manifest.json", json.dumps(manifest).encode())
        sync_tree(output)
        output.rename(dest)
        sync_dir(folder)
    return dest


def file_hashes(folder):
    hashes = {}
    for path in folder.rglob("*"):
        if path.is_symlink() or path.is_junction():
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
            or (
                "history" in manifest
                and history_digest(db, version) != manifest["history"]
            )
            or verify(db, destination, version) != manifest["records"]
        ):
            raise RuntimeError("Recovered database failed verification")
    sync_tree(destination)
    sync_dir(destination.parent)
