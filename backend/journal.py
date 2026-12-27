"""Laptop and authenticated-source mutation groups. The caller owns BEGIN IMMEDIATE and commit."""

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from uuid import uuid4

from . import domain, sync_contract
from .models import MODELS


def uid():
    return str(uuid4())


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def schema(db):
    db.execute("""CREATE TABLE sync_dataset(
        singleton INTEGER PRIMARY KEY CHECK(singleton=1), dataset TEXT NOT NULL,
        epoch TEXT NOT NULL, environment TEXT NOT NULL, protocol INTEGER NOT NULL)""")
    db.execute("""CREATE TABLE sync_operations(
        dataset TEXT, epoch TEXT, source TEXT, operation_id TEXT,
        transaction_id TEXT NOT NULL, payload_hash TEXT NOT NULL,
        outcome TEXT NOT NULL CHECK(json_valid(outcome)),
        PRIMARY KEY(dataset,epoch,source,operation_id)) WITHOUT ROWID""")
    db.execute("""CREATE TABLE sync_changes(
        seq INTEGER PRIMARY KEY AUTOINCREMENT,
        dataset TEXT NOT NULL, epoch TEXT NOT NULL, source TEXT NOT NULL,
        operation_id TEXT NOT NULL, transaction_id TEXT NOT NULL,
        kind TEXT NOT NULL, id TEXT NOT NULL, revision INTEGER NOT NULL CHECK(revision>0),
        action TEXT NOT NULL CHECK(action IN ('baseline','create','update','delete','recover')),
        doc TEXT, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        CHECK((action='delete' AND doc IS NULL) OR
              (action!='delete' AND doc IS NOT NULL AND json_valid(doc))),
        UNIQUE(dataset,epoch,kind,id,revision),
        UNIQUE(dataset,epoch,source,operation_id),
        FOREIGN KEY(dataset,epoch,source,operation_id)
          REFERENCES sync_operations DEFERRABLE INITIALLY DEFERRED)""")
    db.execute("CREATE INDEX change_order ON sync_changes(dataset,epoch,seq)")
    db.execute(
        "CREATE INDEX operation_group ON sync_operations(dataset,epoch,source,transaction_id)"
    )
    db.execute("""CREATE TABLE sync_records(
        dataset TEXT, epoch TEXT, kind TEXT, id TEXT,
        revision INTEGER NOT NULL CHECK(revision>0),
        deleted INTEGER NOT NULL CHECK(deleted IN (0,1)),
        parent TEXT, last_seq INTEGER NOT NULL UNIQUE REFERENCES sync_changes(seq),
        source TEXT NOT NULL, doc_hash TEXT NOT NULL,
        PRIMARY KEY(dataset,epoch,kind,id)) WITHOUT ROWID""")
    # REPLACE can bypass DELETE triggers on connections without recursive_triggers.
    db.execute("""CREATE TRIGGER no_replace_change BEFORE INSERT ON sync_changes
        WHEN EXISTS(SELECT 1 FROM sync_changes WHERE seq=NEW.seq
          OR (dataset,epoch,kind,id,revision)=(NEW.dataset,NEW.epoch,NEW.kind,NEW.id,NEW.revision)
          OR (dataset,epoch,source,operation_id)=(NEW.dataset,NEW.epoch,NEW.source,NEW.operation_id))
        BEGIN SELECT RAISE(ABORT,'Immutable history'); END""")
    db.execute("""CREATE TRIGGER no_replace_operation BEFORE INSERT ON sync_operations
        WHEN EXISTS(SELECT 1 FROM sync_operations WHERE
          (dataset,epoch,source,operation_id)=(NEW.dataset,NEW.epoch,NEW.source,NEW.operation_id))
        BEGIN SELECT RAISE(ABORT,'Immutable history'); END""")
    for table in ("sync_changes", "sync_operations"):
        for event in ("update", "delete"):
            db.execute(f"""CREATE TRIGGER immutable_{table}_{event} BEFORE {event} ON {table}
                         BEGIN SELECT RAISE(ABORT,'Immutable history'); END""")


def scope(db):
    return db.execute(
        "SELECT dataset,epoch FROM sync_dataset WHERE singleton=1"
    ).fetchone()


@dataclass(frozen=True)
class Change:
    kind: str
    id: str
    doc: dict | None
    expected: int | None = None
    operation: str = field(default_factory=uid)


@dataclass(frozen=True)
class Group:
    workspace: tuple[str, str]
    transaction: str = field(default_factory=uid)
    source: str = "laptop"


def version(db, kind, key):
    return db.execute(
        """SELECT revision,deleted FROM sync_records
        WHERE dataset=? AND epoch=? AND kind=? AND id=?""",
        (*scope(db), kind, key),
    ).fetchone() or (0, 0)


def _append(db, group, change, revision, action, item, parent):
    doc = canonical(item) if item is not None else None
    identity = (*group.workspace, change.kind, change.id)
    seq = db.execute(
        """INSERT INTO sync_changes
        (dataset,epoch,kind,id,source,operation_id,transaction_id,revision,action,doc)
        VALUES (?,?,?,?,?,?,?,?,?,?)""",
        (
            *identity,
            group.source,
            change.operation,
            group.transaction,
            revision,
            action,
            doc,
        ),
    ).lastrowid
    db.execute(
        """INSERT INTO sync_records
        (dataset,epoch,kind,id,revision,deleted,parent,last_seq,source,doc_hash)
        VALUES (?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT(dataset,epoch,kind,id) DO UPDATE SET
          revision=excluded.revision,deleted=excluded.deleted,parent=excluded.parent,
          last_seq=excluded.last_seq,source=excluded.source,doc_hash=excluded.doc_hash""",
        (
            *identity,
            revision,
            int(item is None),
            parent,
            seq,
            group.source,
            digest(item),
        ),
    )
    return seq


def _receipt(db, group, operation, fingerprint, result):
    db.execute(
        """INSERT INTO sync_operations VALUES (?,?,?,?,?,?,?)""",
        (
            *group.workspace,
            group.source,
            operation,
            group.transaction,
            fingerprint,
            canonical(result),
        ),
    )


def baseline(db):
    group = Group(scope(db))
    for kind in MODELS:
        for key, raw in db.execute(f"SELECT id,doc FROM {kind} ORDER BY id"):
            item = domain.document(kind, json.loads(raw))
            change = Change(kind, key, item)
            parent = item[domain.LINKS[kind][0]] if kind in domain.LINKS else None
            seq = _append(db, group, change, 1, "baseline", item, parent)
            _receipt(
                db,
                group,
                change.operation,
                digest(["baseline", kind, item]),
                {"revision": 1, "seq": seq},
            )


def _mutate(db, group, change, recover):
    kind, key, item = change.kind, change.id, change.doc
    if kind not in MODELS:
        raise ValueError("Unknown record kind")
    rev, deleted = version(db, kind, key)
    if change.expected is not None and change.expected != rev:
        raise ValueError("Stale record revision")
    row = db.execute(f"SELECT doc FROM {kind} WHERE id=?", (key,)).fetchone()
    old = domain.document(kind, json.loads(row[0])) if row else None
    if bool(old) != bool(rev and not deleted):
        raise RuntimeError("Record metadata mismatch")
    if item is not None:
        item = domain.document(kind, item)
        if item["id"] != key:
            raise ValueError("Record identity mismatch")
        if deleted and (kind, key, rev) not in recover:
            raise ValueError("Deleted identity requires reviewed CSV recovery")
        domain.check_topics(db, kind, item)
        if kind == "attachments":
            from .recovery import read_pdf

            read_pdf(
                Path(db.execute("pragma database_list").fetchone()[2]).parent,
                item["digest"],
            )
    if old == item:
        return {"revision": rev, "seq": None, "document": old}
    if old:
        domain.protect_links(db, kind, old, item)
    if item is None:
        action = "delete"
        db.execute(f"DELETE FROM {kind} WHERE id=?", (key,))
    else:
        action = "recover" if deleted else "update" if old else "create"
        db.execute(
            f"""INSERT INTO {kind}(id,doc) VALUES(?,?)
            ON CONFLICT(id) DO UPDATE SET doc=excluded.doc""",
            (key, canonical(item)),
        )
    parent = (item or old)[domain.LINKS[kind][0]] if kind in domain.LINKS else None
    seq = _append(db, group, change, rev + 1, action, item, parent)
    return {"revision": rev + 1, "seq": seq, "document": item}


class ReplayMismatch(ValueError):
    pass


def apply(db, changes, *, group=None, recover=frozenset()):
    return _apply(db, changes, group=group, recover=recover)


def apply_push(
    db, scope_value, source, payload, *, before_group=None, before_operation=None
):
    """Persist a pre-authorized source group under the caller's write lock."""
    sync_contract.identifier(source)
    if db.execute("SELECT environment,protocol FROM sync_dataset").fetchone() != (
        scope_value["environment"],
        scope_value["protocol"],
    ):
        raise ValueError("Incompatible sync scope")
    operations = sync_contract.validate_group(payload)
    group = Group(
        (scope_value["dataset"], scope_value["epoch"]), payload["transaction"], source
    )
    fingerprint = sync_contract.fingerprint(
        sync_contract.logical("push", scope_value, source, payload)
    )
    changes = [
        Change(
            op["table"], op["id"], op["document"], op["baseRevision"], op["operation"]
        )
        for op in operations
    ]
    return _apply(
        db,
        changes,
        group=group,
        fingerprint=fingerprint,
        actions=[op["action"] for op in operations],
        before_group=before_group,
        before_operation=before_operation,
    )


def _apply(
    db,
    changes,
    *,
    group,
    recover=frozenset(),
    fingerprint=None,
    actions=None,
    before_group=None,
    before_operation=None,
):
    """Replay only complete identical groups, before checking current revisions."""
    if not db.in_transaction:
        raise RuntimeError("Mutation requires a transaction")
    if not changes:
        if group is not None:
            raise ValueError("Empty transaction group")
        return []
    explicit = group is not None
    current = scope(db)
    group = group or Group(current)
    if group.workspace != current:
        raise ValueError("Workspace epoch changed")
    operations = [c.operation for c in changes]
    if len(set(operations)) != len(changes):
        raise ValueError("Duplicate operation")
    fingerprint = fingerprint or digest(
        [[c.operation, c.kind, c.id, c.doc, c.expected] for c in changes]
    )
    prior = {
        op: (stored, outcome)
        for op, stored, outcome in db.execute(
            """SELECT operation_id,payload_hash,outcome FROM sync_operations
        WHERE dataset=? AND epoch=? AND source=? AND transaction_id=?""",
            (*current, group.source, group.transaction),
        )
    }
    if prior:
        if set(prior) != set(operations) or any(
            stored != fingerprint for stored, _ in prior.values()
        ):
            raise ReplayMismatch("Transaction membership or payload changed")
        return [json.loads(prior[op][1]) for op in operations]
    db.execute("SAVEPOINT mutations")
    try:
        # Iterate only the submitted IDs and probe the source-scoped receipt key.
        # CROSS JOIN prevents a history scan from nesting a full scan of the batch.
        if db.execute(
            """SELECT 1 FROM json_each(?) ids CROSS JOIN sync_operations o ON o.operation_id=ids.value
            WHERE dataset=? AND epoch=? AND source=? LIMIT 1""",
            (canonical(operations), *current, group.source),
        ).fetchone():
            raise ReplayMismatch("Operation already belongs to another group")
        if before_group is not None:
            before_group()
        results = []
        for index, change in enumerate(changes):
            if before_operation is not None:
                change = before_operation(index, change)
            if actions is not None:
                rev, deleted = version(db, change.kind, change.id)
                action = actions[index]
                if (action == "create" and rev != 0) or (
                    action != "create" and (not rev or deleted)
                ):
                    raise ValueError("Action does not match current identity")
            result = _mutate(db, group, change, recover)
            if actions is not None:
                result.update(
                    transaction=group.transaction,
                    source=group.source,
                    fingerprint=fingerprint,
                    operation=change.operation,
                    table=change.kind,
                    id=change.id,
                )
            if explicit or result["seq"] is not None:
                _receipt(db, group, change.operation, fingerprint, result)
            results.append(result)
        db.execute("RELEASE mutations")
        return results
    except Exception:
        if db.in_transaction:
            db.execute("ROLLBACK TO mutations")
            db.execute("RELEASE mutations")
        raise


def registration_schema(db):
    db.execute("""CREATE TABLE sync_devices(
        registration TEXT PRIMARY KEY NOT NULL, device TEXT NOT NULL,
        deployment TEXT NOT NULL, dataset TEXT NOT NULL, epoch TEXT NOT NULL,
        token_hash TEXT UNIQUE NOT NULL, registered INTEGER NOT NULL,
        revoked INTEGER, active INTEGER UNIQUE GENERATED ALWAYS AS
        (CASE WHEN revoked IS NULL THEN 1 END) STORED)""")
    db.execute("""CREATE TABLE sync_pairing(
        singleton INTEGER PRIMARY KEY CHECK(singleton=1), challenge TEXT NOT NULL,
        deployment TEXT NOT NULL, dataset TEXT NOT NULL, epoch TEXT NOT NULL,
        expires INTEGER NOT NULL, failures INTEGER DEFAULT 0, device TEXT,
        handle TEXT, match_id TEXT, approved INTEGER DEFAULT 0)""")


def revoke(db):
    db.execute("DELETE FROM sync_pairing")
    db.execute("UPDATE sync_devices SET revoked=unixepoch() WHERE active=1")


def delivery_schema(db):
    db.execute("""CREATE TABLE sync_conflicts(
        dataset TEXT NOT NULL, epoch TEXT NOT NULL, source TEXT NOT NULL,
        conflict TEXT NOT NULL, version INTEGER NOT NULL CHECK(version>0),
        fingerprint TEXT NOT NULL, evidence TEXT NOT NULL CHECK(json_type(evidence)='object'),
        decision TEXT CHECK(decision IS NULL OR json_type(decision)='object'),
        PRIMARY KEY(dataset,epoch,source,conflict)) WITHOUT ROWID""")
    db.execute("""CREATE TABLE sync_pdf_holds(
        dataset TEXT NOT NULL, epoch TEXT NOT NULL, transaction_id TEXT NOT NULL,
        attachment TEXT NOT NULL, paper TEXT NOT NULL, digest TEXT NOT NULL,
        name TEXT NOT NULL, role TEXT NOT NULL,
        PRIMARY KEY(dataset,epoch,transaction_id,attachment)) WITHOUT ROWID""")
