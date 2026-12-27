"""Stage 8.2 private exchange. The listener authenticates before calling this service."""

import asyncio
import json
import sqlite3
from dataclasses import replace
from itertools import groupby

from fastapi import HTTPException
from fastapi.responses import Response
from pydantic import ValidationError
from starlette.requests import ClientDisconnect

from . import domain, journal, recovery, store
from . import sync_contract as contract
from .models import MODELS

ORDINARY_BYTES = 1024**2
EXCEPTION_BYTES = 16 * ORDINARY_BYTES
ORDINARY_OPS = 100
EXCEPTION_OPS = 50_000
ACK_IDS = 100
BODY_SECONDS = 60
SIZE_ERROR = (
    "Atomic transfer exceeds the sync limit. Split independent work or export recovery."
)


class Conflict(ValueError):
    """A valid proposal requires review against the current workspace."""


class DependencyMissing(ValueError):
    pass


def encode(data):
    return json.dumps(
        data, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    ).encode()


def json_response(raw):
    return Response(raw, media_type="application/json")


def fields(data, names):
    if not isinstance(data, dict) or set(data) != set(names.split()):
        raise ValueError("Unexpected exchange fields")
    return data


async def read_request(request, limit):
    raw = bytearray()
    try:
        async with asyncio.timeout(BODY_SECONDS):
            async for part in request.stream():
                if len(raw) + len(part) > limit:
                    raise HTTPException(413, SIZE_ERROR)
                raw.extend(part)
        return contract.parse(raw)
    except ClientDisconnect:
        raise HTTPException(400, "Incomplete sync request") from None
    except TimeoutError:
        raise HTTPException(408, "Sync request body timed out") from None
    except (ValueError, OverflowError, RecursionError):
        raise HTTPException(400, "Expected canonical UTF-8 JSON") from None


def identity_fields(info):
    return {k: info[k] for k in ("scope", "device", "registration")}


def verify_sender(body, info):
    scope = body["scope"]
    if (
        not isinstance(scope, dict)
        or type(scope.get("protocol")) is not int
        or any(body[k] != v for k, v in identity_fields(info).items())
    ):
        raise HTTPException(409, "Incompatible workspace or registration")


def boundary(db, seq, high):
    if not 0 <= seq <= high:
        raise HTTPException(409, "Cursor is outside the active journal")
    if seq == 0:
        return
    workspace = journal.scope(db)
    position = db.execute(
        "SELECT source,transaction_id FROM sync_changes WHERE dataset=? AND epoch=? AND seq=?",
        (*workspace, seq),
    ).fetchone()
    following = db.execute(
        """SELECT source,transaction_id FROM sync_changes WHERE dataset=? AND epoch=?
        AND seq>? ORDER BY seq LIMIT 1""",
        (*workspace, seq),
    ).fetchone()
    if position is None or position == following:
        raise HTTPException(409, "Cursor is not a complete group boundary")


def changes(db, info, after, through):
    boundary(db, after, info["cursor"])
    boundary(db, through, info["cursor"])
    if after > through:
        raise HTTPException(409, "Reversed cursor range")
    prefix = (
        encode(dict(identity_fields(info), after=after, through=through))[:-1]
        + b',"groups":['
    )

    def suffix(cursor):
        return (
            b'],"next":'
            + str(cursor).encode()
            + b',"hasMore":'
            + (b"true}" if cursor < through else b"false}")
        )

    page = []
    current, size = after, len(prefix)
    rows = db.execute(
        """SELECT source,transaction_id,seq,operation_id,kind,id,revision,action,doc
        FROM sync_changes WHERE dataset=? AND epoch=? AND seq>? AND seq<=? ORDER BY seq""",
        (*journal.scope(db), after, through),
    )
    for (source, tx), group in groupby(rows, key=lambda row: row[:2]):
        if page and size >= ORDINARY_BYTES:
            break
        start = (
            encode({"source": source, "transaction": tx, "after": current})[:-1]
            + b',"entries":['
        )
        entries = []
        group_bytes = len(start)
        for _, _, seq, op, table, key, rev, action, doc in group:
            entry = encode(
                {
                    "sequence": seq,
                    "operation": op,
                    "table": table,
                    "id": key,
                    "revision": rev,
                    "action": action,
                    "document": json.loads(doc) if doc else None,
                }
            )
            group_bytes += len(entry) + bool(entries)
            entries.append(entry)
            end = b'],"next":' + str(seq).encode() + b"}"
            page_bytes = size + bool(page) + group_bytes + len(end) + len(suffix(seq))
            if page and page_bytes > ORDINARY_BYTES:
                # The next request starts at the preceding committed boundary.
                return prefix + b",".join(page) + suffix(current)
            if len(entries) > EXCEPTION_OPS or page_bytes > EXCEPTION_BYTES:
                raise HTTPException(413, SIZE_ERROR)
        encoded = start + b",".join(entries) + end
        size += len(encoded) + bool(page)
        page.append(encoded)
        current = seq
    return prefix + b",".join(page) + suffix(current)


def current_record(db, table, key):
    rev, deleted = journal.version(db, table, key)
    row = db.execute(f"SELECT doc FROM {table} WHERE id=?", (key,)).fetchone()
    return {
        "table": table,
        "id": key,
        "revision": rev,
        "deleted": bool(deleted),
        "document": json.loads(row[0]) if row else None,
    }


def conflict_metadata(db, info, key):
    return db.execute(
        """SELECT version,fingerprint,decision FROM sync_conflicts
        WHERE dataset=? AND epoch=? AND source=? AND conflict=?""",
        (*journal.scope(db), info["device"], key),
    ).fetchone()


def reserved_operations(db, info):
    return {
        operation
        for (operation,) in db.execute(
            """SELECT CASE WHEN json_extract(c.evidence,'$.type')='push'
               THEN json_extract(member.value,'$.operation') ELSE member.value END
               FROM sync_conflicts c,json_each(c.evidence,CASE json_extract(c.evidence,'$.type')
                 WHEN 'push' THEN '$.proposal.operations' WHEN 'report' THEN '$.report.operations'
                 ELSE '$.operations' END) member
               WHERE dataset=? AND epoch=? AND source=?""",
            (*journal.scope(db), info["device"]),
        )
    }


def save_conflict(db, info, key, fingerprint, payload):
    db.execute(
        "INSERT INTO sync_conflicts VALUES(?,?,?,?,1,?,?,NULL)",
        (
            *journal.scope(db),
            info["device"],
            key,
            fingerprint,
            journal.canonical(payload),
        ),
    )
    return {
        "status": "conflict",
        "conflict": key,
        "version": 1,
        "fingerprint": fingerprint,
    }


def dependency_receipt(db, info, operation):
    row = db.execute(
        "SELECT outcome FROM sync_operations WHERE dataset=? AND epoch=? AND source=? AND operation_id=?",
        (*journal.scope(db), info["device"], operation),
    ).fetchone()
    return json.loads(row[0]) if row else None


def live_links(kind, document):
    links = []
    if kind in domain.LINKS:
        field, target = domain.LINKS[kind]
        links.append((target, document[field]))
    if kind == "attempts":
        links.extend(
            ("topics", row["topic"]) for row in document["rows"] if row["topic"]
        )
    return set(links)


def check_member(db, info, operation, change):
    kind, key = change.kind, change.id
    doc = change.doc
    if doc is not None:
        # Fingerprinting has already taken place on the original payload.
        doc = domain.document(kind, doc)
        if doc["id"] != key:
            raise ValueError("Record identity mismatch")
        raw_links = live_links(kind, doc)
        for table, parent in raw_links:
            revision, deleted = journal.version(db, table, parent)
            if deleted:
                raise Conflict("A required parent or topic was deleted")
            if not revision:
                raise DependencyMissing("Save the parent or topic first")
    else:
        raw_links = set()
    rev, deleted = journal.version(db, kind, key)
    action = operation["action"]
    if deleted or (action == "create" and rev):
        raise Conflict("Record identity is in use or deleted")
    if action != "create" and not rev:
        raise Conflict("Record is missing from this history")
    pred = operation["predecessor"]
    if pred is not None:
        prior = dependency_receipt(db, info, pred)
        if prior is None:
            raise DependencyMissing("Predecessor receipt is missing")
        if (prior["table"], prior["id"], prior["revision"]) != (
            kind,
            key,
            change.expected,
        ):
            raise Conflict("Predecessor does not match the proposed base")
    for dependency in operation["dependencies"]:
        prior = dependency_receipt(db, info, dependency)
        if prior is None:
            raise DependencyMissing("Dependency receipt is missing")
        if (prior["table"], prior["id"]) not in raw_links:
            raise ValueError("Dependency does not identify a linked record")
    if change.expected != rev:
        if (
            action == "update"
            and 0 < change.expected < rev
            and current_record(db, kind, key)["document"] == doc
        ):
            return replace(change, doc=doc, expected=rev)
        raise Conflict("Record revision changed")
    return replace(change, doc=doc)


def reviewed_holds(db, info, payload, operations):
    """Verify the exact cascade and second confirmation before creating any tombstones."""
    actual_deletes = {
        (op["table"], op["id"]): op["baseRevision"]
        for op in operations
        if op["action"] == "delete"
    }
    papers = {key for table, key in actual_deletes if table == "papers"}
    attachments = {key for table, key in actual_deletes if table == "attachments"}
    review = payload["review"]
    if not papers:
        if review is not None or attachments:
            raise ValueError("Attachment deletion requires a reviewed paper cascade")
        return
    entries = fields(review, "papers")["papers"]
    if not isinstance(entries, list) or len(entries) != len(papers):
        raise Conflict("Review every paper cascade")
    reviewed, held = set(), set()
    for entry in entries:
        fields(entry, "paper members attachments")
        paper = contract.identifier(entry["paper"])
        if paper not in papers or paper in reviewed:
            raise ValueError("Unexpected reviewed paper")
        reviewed.add(paper)
        actual = {("papers", paper): journal.version(db, "papers", paper)[0]}
        files = {}
        for table in ("attempts", "thresholds", "attachments"):
            for key, raw in db.execute(
                f"SELECT id,doc FROM {table} WHERE parent=?", (paper,)
            ):
                revision, _ = journal.version(db, table, key)
                actual[table, key] = revision
                if table == "attachments":
                    files[key] = (revision, json.loads(raw))
        claimed = {}
        if not isinstance(entry["members"], list):
            raise TypeError("Expected reviewed members")
        for member in entry["members"]:
            fields(member, "table id revision")
            key = member["table"], contract.identifier(member["id"])
            if key in claimed:
                raise ValueError("Duplicate reviewed member")
            claimed[key] = contract.counter(member["revision"])
        if actual != claimed or any(
            actual_deletes.get(key) != rev for key, rev in actual.items()
        ):
            raise Conflict("Paper cascade changed. Renew the deletion review")
        confirms = entry["attachments"]
        if files:
            if not isinstance(confirms, list):
                raise Conflict("Confirm the PDFs separately")
            supplied = {}
            for item in confirms:
                fields(item, "id revision digest")
                key = contract.identifier(item["id"])
                if key in supplied:
                    raise ValueError("Duplicate attachment confirmation")
                supplied[key] = (contract.counter(item["revision"]), item["digest"])
            if supplied != {k: (r, d["digest"]) for k, (r, d) in files.items()}:
                raise Conflict("PDF confirmation no longer matches")
        elif confirms is not None and confirms != []:
            raise Conflict("PDF confirmation no longer matches")
        for key, (_, doc) in files.items():
            recovery.read_pdf(store.ROOT, doc["digest"])
            db.execute(
                "INSERT INTO sync_pdf_holds VALUES(?,?,?,?,?,?,?,?)",
                (
                    *journal.scope(db),
                    payload["transaction"],
                    key,
                    paper,
                    doc["digest"],
                    doc["name"],
                    doc["role"],
                ),
            )
            held.add(key)
    if held != attachments:
        raise ValueError("Attachment deletion is outside the reviewed cascade")


def capture_conflict(db, payload, operations, reason):
    evidence = {
        "type": "push",
        "reason": reason,
        "proposal": payload,
        "records": [],
        "related": [],
    }
    related = set()
    for op in operations:
        table, key = op["table"], op["id"]
        current = current_record(db, table, key)
        row = db.execute(
            """SELECT doc FROM sync_changes WHERE dataset=? AND epoch=? AND kind=? AND id=? AND revision=?""",
            (*journal.scope(db), table, key, op["baseRevision"]),
        ).fetchone()
        evidence["records"].append(
            {
                "current": current,
                "baseRevision": op["baseRevision"],
                "baseKnown": row is not None,
                "base": json.loads(row[0]) if row and row[0] else None,
            }
        )
        if op["document"] is not None:
            normalized = domain.document(table, op["document"])
            related.update(live_links(table, normalized))
            if table in domain.UNIQUE:
                keys = domain.UNIQUE[table]
                clauses = " AND ".join(
                    f"json_extract(doc,'$.{field}') collate nocase=?" for field in keys
                )
                for (other,) in db.execute(
                    f"SELECT id FROM {table} WHERE id!=? AND {clauses}",
                    (key, *(normalized[field] for field in keys)),
                ):
                    related.add((table, other))
        if op["action"] != "create":
            for child, (_, parent) in domain.LINKS.items():
                if parent == table:
                    related.update(
                        (child, r[0])
                        for r in db.execute(
                            f"SELECT id FROM {child} WHERE parent=?", (key,)
                        )
                    )
            if table == "topics":
                related.update(
                    ("attempts", r[0])
                    for r in db.execute(
                        """SELECT DISTINCT attempts.id FROM attempts,json_each(doc,'$.rows') q
                    WHERE json_extract(q.value,'$.topic')=?""",
                        (key,),
                    )
                )
    evidence["related"] = [current_record(db, t, k) for t, k in sorted(related)]
    return evidence


def apply_group(db, info, group, reserved):
    tx = group.get("transaction") if isinstance(group, dict) else None
    try:
        ops = contract.validate_group(group)
        digest = contract.fingerprint(
            contract.logical("push", info["scope"], info["device"], group)
        )
        for op in ops:
            if op["table"] not in MODELS:
                raise ValueError("Unknown record table")
            if op["table"] == "attachments" and op["action"] != "delete":
                raise ValueError(
                    "Only reviewed cascades can delete attachment metadata"
                )
            if (op["action"] == "create") != (op["baseRevision"] == 0):
                raise ValueError("Invalid base revision for action")
            # Validate UUID references before Pydantic's normalization.
            if op["document"] is not None:
                for field in (
                    "id",
                    *(
                        [domain.LINKS[op["table"]][0]]
                        if op["table"] in domain.LINKS
                        else []
                    ),
                ):
                    contract.identifier(op["document"].get(field))
                if op["table"] == "attempts":
                    for row in op["document"].get("rows", []):
                        if row.get("topic") is not None:
                            contract.identifier(row["topic"])
                domain.document(op["table"], op["document"])
    except (ValueError, TypeError, AttributeError) as exc:
        reason = (
            "Invalid study document"
            if isinstance(exc, ValidationError)
            else "Invalid mutation group"
        )
        return {
            "transaction": tx if isinstance(tx, str) and len(tx) == 36 else None,
            "status": "invalid",
            "reason": reason,
        }
    result = {"transaction": tx, "fingerprint": digest}
    stored = conflict_metadata(db, info, tx)
    if stored:
        if stored[1] == digest:
            return dict(result, status="conflict", conflict=tx, version=stored[0])
        return dict(result, status="invalid", reason="Transaction UUID already used")
    duplicate = (
        db.execute(
            "SELECT 1 FROM sync_operations WHERE dataset=? AND epoch=? AND source=? AND transaction_id=?",
            (*journal.scope(db), info["device"], tx),
        ).fetchone()
        is not None
    )

    def preflight():
        if any(op["operation"] in reserved for op in ops):
            raise journal.ReplayMismatch("Operation already covered by a conflict")
        reviewed_holds(db, info, group, ops)

    try:
        receipts = journal.apply_push(
            db,
            info["scope"],
            info["device"],
            group,
            before_group=preflight,
            before_operation=lambda index, change: check_member(
                db, info, ops[index], change
            ),
        )
    except DependencyMissing as exc:
        return dict(result, status="dependency_missing", reason=str(exc))
    except journal.ReplayMismatch:
        return dict(
            result,
            status="invalid",
            reason="Transaction or operation UUID already used",
        )
    except (Conflict, domain.RelationshipConflict, sqlite3.IntegrityError) as exc:
        if isinstance(exc, (Conflict, domain.RelationshipConflict)):
            reason = str(exc)
        elif exc.sqlite_errorname == "SQLITE_CONSTRAINT_UNIQUE":
            reason = "Another record uses the same natural key"
        elif exc.sqlite_errorname == "SQLITE_CONSTRAINT_FOREIGNKEY":
            reason = "A linked record prevents this change"
        else:
            raise
        evidence = capture_conflict(db, group, ops, reason)
        outcome = save_conflict(db, info, tx, digest, evidence)
        reserved.update(op["operation"] for op in ops)
        return result | outcome
    except (ValueError, TypeError):
        return dict(
            result, status="invalid", reason="Invalid relationship or deletion review"
        )
    return dict(
        result, status="duplicate" if duplicate else "accepted", receipts=receipts
    )


def report_conflict(db, info, report):
    try:
        fields(report, "id version reason operations evidence")
        key = contract.identifier(report["id"])
        if contract.counter(report["version"]) != 1:
            raise ValueError("Expected initial report version")
        ops = report["operations"]
        if not isinstance(ops, list) or not ops or len(ops) > EXCEPTION_OPS:
            raise ValueError("Invalid covered operations")
        if len({contract.identifier(op) for op in ops}) != len(ops):
            raise ValueError("Duplicate covered operation")
        if (
            not isinstance(report["reason"], str)
            or not 1 <= len(report["reason"]) <= 250
        ):
            raise ValueError("Missing reason")
        if not isinstance(report["evidence"], dict) or not report["evidence"]:
            raise ValueError("Missing evidence")
    except (TypeError, ValueError):
        return {
            "report": None,
            "status": "invalid",
            "reason": "Invalid conflict report",
        }
    digest = contract.fingerprint(
        contract.logical("conflict-report", info["scope"], info["device"], report)
    )
    stored = conflict_metadata(db, info, key)
    if stored:
        if digest != stored[1]:
            return {
                "report": key,
                "status": "invalid",
                "reason": "Conflict UUID already used",
            }
        return {
            "report": key,
            "status": "duplicate",
            "conflict": key,
            "version": stored[0],
            "fingerprint": digest,
        }
    if db.execute(
        "SELECT 1 FROM sync_operations WHERE dataset=? AND epoch=? AND source=? AND transaction_id=?",
        (*journal.scope(db), info["device"], key),
    ).fetchone():
        return {
            "report": key,
            "status": "invalid",
            "reason": "Conflict UUID already used",
        }
    return (
        {"report": key}
        | save_conflict(db, info, key, digest, {"type": "report", "report": report})
        | {"status": "reported"}
    )


def push(db, info, body):
    fields(body, "scope device registration groups reports")
    verify_sender(body, info)
    groups, reports = body["groups"], body["reports"]
    if (
        not isinstance(groups, list)
        or not isinstance(reports, list)
        or not (groups or reports)
    ):
        raise ValueError("Expected a batch of groups or reports")
    if len(groups) + len(reports) > ORDINARY_OPS:
        raise HTTPException(413, SIZE_ERROR)
    count = sum(
        len(g["operations"])
        if isinstance(g, dict) and isinstance(g.get("operations"), list)
        else 1
        for g in groups
    )
    count += sum(
        len(r["operations"])
        if isinstance(r, dict) and isinstance(r.get("operations"), list)
        else 1
        for r in reports
    )
    if count > EXCEPTION_OPS or (
        len(groups) + len(reports) > 1
        and (count > ORDINARY_OPS or len(contract.canonical(body)) > ORDINARY_BYTES)
    ):
        raise HTTPException(413, SIZE_ERROR)
    # Independent outcomes share the outer write lock. Any unexpected failure (including
    # an oversized result envelope) rolls back this batch before a response is sent.
    prefix = encode(identity_fields(info))[:-1] + b',"outcomes":['
    items, size = [], len(prefix) + 2

    def outcomes():
        for report in reports:
            yield report_conflict(db, info, report)
        if groups:
            reserved = reserved_operations(db, info)
            for group in groups:
                yield apply_group(db, info, group, reserved)

    for outcome in outcomes():
        entry = encode(outcome)
        size += len(entry) + bool(items)
        if size > EXCEPTION_BYTES:
            raise HTTPException(413, SIZE_ERROR)
        items.append(entry)
    return prefix + b",".join(items) + b"]}"


def acknowledge(db, info, body):
    fields(body, "scope device registration cursor conflicts")
    verify_sender(body, info)
    cursor = contract.counter(body["cursor"])
    boundary(db, cursor, info["cursor"])
    ids = body["conflicts"]
    if not isinstance(ids, list) or len(ids) > ACK_IDS:
        raise HTTPException(413, "Acknowledge at most 100 conflicts per request")
    if len({contract.identifier(key) for key in ids}) != len(ids):
        raise ValueError("Duplicate conflict UUID")
    decisions = []
    for key in ids:
        stored = conflict_metadata(db, info, key)
        decisions.append(
            {
                "id": key,
                "version": stored[0] if stored else None,
                "decision": json.loads(stored[2]) if stored and stored[2] else None,
            }
        )
    raw = encode(dict(identity_fields(info), cursor=cursor, conflicts=decisions))
    if len(raw) > EXCEPTION_BYTES:
        raise HTTPException(413, SIZE_ERROR)
    return raw
