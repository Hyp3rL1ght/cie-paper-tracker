"""Opt-in disposable pairing and exchange listener. Run one worker."""

import asyncio
import hashlib
import json
import os
import re
import secrets
import sqlite3
import time
from collections import deque
from pathlib import Path
from uuid import UUID

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.datastructures import Headers, MutableHeaders

from . import domain, journal, store, sync, sync_contract
from .models import MODELS

PREFIX = "/api/sync/v1/"
CODE_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
CODE_PATTERN = re.compile(f"[{CODE_ALPHABET}]{{8}}")
CODE_FAILURE_LIMIT = 5
remote = FastAPI(
    openapi_url=None, docs_url=None, redoc_url=None, redirect_slashes=False
)
attempts = deque()
pages = {}


def incremental():
    return os.getenv("PAIR_STAGE", "7") == "8"


def config():
    host = os.getenv("PAIR_HOST", "")
    deployment = os.getenv("PAIR_DEPLOYMENT", "")
    if (
        os.getenv("TRACKER_TAILSCALE_HOST")
        or os.getenv("TRACKER_TAILSCALE_ORIGIN")
        or os.getenv("PAIR_STAGE", "7") not in ("7", "8")
        or not store.ROOT.is_relative_to(
            Path("tmp/phase8" if incremental() else "tmp/phase7").resolve()
        )
        or not re.fullmatch(r"[a-z0-9-]+\.[a-z0-9-]+\.ts\.net:[1-9]\d{3,4}", host)
        or int(host.split(":")[1]) > 65535
        or not re.fullmatch("[a-f0-9]{32}", deployment)
    ):
        raise HTTPException(404)
    return host, deployment


def sha(value):
    return hashlib.sha256(value.encode()).hexdigest()


def code_verifier(code, salt):
    # Enrollment codes have 40 bits of entropy. Slow offline guesses against
    # copied fixture databases while keeping the stricter online attempt limit.
    return hashlib.scrypt(
        code.encode("ascii"), salt=salt, n=2**14, r=8, p=1, dklen=32
    ).hex()


def matches_code(code, challenge):
    if not isinstance(code, str) or not CODE_PATTERN.fullmatch(code):
        return False
    version, _, stored = challenge.partition(":")
    if version != "scrypt":
        return False
    salt, _, digest = stored.partition(":")
    return secrets.compare_digest(code_verifier(code, bytes.fromhex(salt)), digest)


def identity(db):
    host, deployment = config()
    dataset, epoch, environment, protocol = db.execute(
        "SELECT dataset,epoch,environment,protocol FROM sync_dataset"
    ).fetchone()
    if (environment, protocol) != ("dev", 1):
        raise HTTPException(409)
    return {
        "dataset": dataset,
        "epoch": epoch,
        "environment": environment,
        "protocol": protocol,
        "deployment": deployment,
        "endpoint": "https://" + host,
    }


def active(db):
    row = db.execute(
        "SELECT device,registration FROM sync_devices WHERE active=1"
    ).fetchone()
    return {"device": row[0], "registration": row[1]} if row else {}


def pending(db, scope):
    db.row_factory = sqlite3.Row
    return db.execute(
        """SELECT * FROM sync_pairing WHERE expires>? AND deployment=?
        AND dataset=? AND epoch=? AND failures<?""",
        (
            int(time.time()),
            scope["deployment"],
            scope["dataset"],
            scope["epoch"],
            CODE_FAILURE_LIMIT,
        ),
    ).fetchone()


def admin(db, body):
    scope = identity(db)
    current = active(db)
    row = pending(db, scope)
    action = body.get("action")
    if action == "inspect":
        return dict(
            **scope,
            **current,
            match=row["match_id"] if row else None,
            candidate=row["device"] if row else None,
            expires=row["expires"] if row else None,
        )
    if body.get("registration") != current.get("registration"):
        raise HTTPException(409)
    if action == "issue":
        code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(8))
        salt = secrets.token_bytes(16)
        db.execute(
            """INSERT OR REPLACE INTO sync_pairing
        (singleton,challenge,deployment,dataset,epoch,expires) VALUES(1,?,?,?,?,?)""",
            (
                f"scrypt:{salt.hex()}:{code_verifier(code, salt)}",
                scope["deployment"],
                scope["dataset"],
                scope["epoch"],
                int(time.time()) + 300,
            ),
        )
        return {"code": f"{code[:4]}-{code[4:]}"}
    if action == "cancel":
        db.execute("DELETE FROM sync_pairing")
    elif action == "revoke" and current:
        journal.revoke(db)
    elif (
        action == "approve"
        and row
        and row["match_id"]
        and body.get("match") == row["match_id"]
        and body.get("candidate") == row["device"]
    ):
        db.execute("UPDATE sync_pairing SET approved=1")
    else:
        raise HTTPException(409)
    return {}


async def small(request):
    buf = bytearray()
    try:
        async with asyncio.timeout(sync.BODY_SECONDS):
            async for chunk in request.stream():
                if len(buf) + len(chunk) > 4096:
                    raise HTTPException(413)
                buf.extend(chunk)
    except TimeoutError:
        raise HTTPException(408) from None
    try:
        data = json.loads(buf)
        if isinstance(data, dict):
            return data
    except (ValueError, RecursionError):
        pass
    raise HTTPException(400)


def install_admin(app):
    @app.post("/api/pairing-admin")
    async def manage(request: Request):
        host = request.headers.get("host", "")
        if (
            request.client.host != "127.0.0.1"
            or not re.fullmatch(r"127\.0\.0\.1:\d+", host)
            or request.headers.get("origin") != "http://" + host
            or any(
                k.startswith(("forwarded", "x-forwarded", "tailscale-"))
                for k in request.headers
            )
        ):
            raise HTTPException(403)
        body = await small(request)
        with store.database() as db:
            return admin(db, body)


def exchange(db, body):
    scope = identity(db)
    if (
        not isinstance(body.get("scope"), dict)
        or type(body["scope"].get("protocol")) is not int
    ):
        raise HTTPException(409)
    if body.get("scope") != scope and body.get("scope") != {
        k: v for k, v in scope.items() if k not in ("dataset", "epoch")
    }:
        raise HTTPException(409)
    row = pending(db, scope)
    if not row:
        raise HTTPException(401)
    if body.get("action") == "begin" and not row["handle"]:
        code = body.get("code")
        if not matches_code(code, row["challenge"]):
            db.execute(
                """UPDATE sync_pairing SET failures=failures+1,
                challenge=CASE WHEN failures+1>=? THEN '' ELSE challenge END""",
                (CODE_FAILURE_LIMIT,),
            )
            return None  # commit failed attempts
        device = body.get("device")
        try:
            if str(UUID(str(device), version=4)) != device:
                raise ValueError
        except ValueError:
            raise HTTPException(400)
        nonce = body.get("nonce")
        if not isinstance(nonce, str) or not re.fullmatch("[a-f0-9-]{36}", nonce):
            raise HTTPException(400)
        handle = secrets.token_urlsafe(32)
        digest = sha(
            "|".join(
                [
                    code,
                    device,
                    nonce,
                    handle,
                    scope["dataset"],
                    scope["epoch"],
                    scope["deployment"],
                ]
            )
        )
        match = f"{int(digest[:12], 16) % 100000000:08d}"
        db.execute(
            "UPDATE sync_pairing SET challenge='',device=?,handle=?,match_id=?",
            (device, sha(handle), match),
        )
        return {"scope": scope, "handle": handle}
    if (
        body.get("action") != "confirm"
        or body.get("scope") != scope
        or not row["handle"]
        or not secrets.compare_digest(sha(str(body.get("handle"))), row["handle"])
        or body.get("match") != row["match_id"]
        or body.get("device") != row["device"]
    ):
        raise HTTPException(401)
    if not row["approved"]:
        raise HTTPException(409, "Awaiting laptop approval")
    token = secrets.token_urlsafe(32)
    journal.revoke(db)
    db.execute(
        """INSERT INTO sync_devices
        (registration,device,deployment,dataset,epoch,token_hash,registered)
        VALUES(?,?,?,?,?,?,unixepoch())""",
        (
            journal.uid(),
            row["device"],
            scope["deployment"],
            scope["dataset"],
            scope["epoch"],
            sha(token),
        ),
    )
    return dict(scope=scope, token=token, **active(db))


def reject(scope):
    host, _ = config()
    headers = Headers(scope=scope)
    path = scope["raw_path"]
    method = scope["method"]
    query = scope["query_string"]
    routes = {("GET", b"status"), ("GET", b"snapshot"), ("POST", b"pair")}
    if incremental():
        routes |= {("GET", b"changes"), ("POST", b"push"), ("POST", b"ack")}
    allowed = {(m, PREFIX.encode() + part) for m, part in routes}
    if (
        headers.getlist("host") != [host]
        or "origin" in headers
        or (method, path) not in allowed
    ):
        return 404
    if path == (PREFIX + "changes").encode():
        if not re.fullmatch(
            rb"after=(0|[1-9][0-9]{0,15})&through=(0|[1-9][0-9]{0,15})", query
        ):
            return 400
    elif query:
        return 404
    if path == (PREFIX + "pair").encode():
        now = time.monotonic()
        while attempts and attempts[0] < now - 60:
            attempts.popleft()
        if len(attempts) >= 20:
            return 429
        attempts.append(now)
    return None


class PrivateListener:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            if scope["type"] == "websocket":
                await send({"type": "websocket.close", "code": 1008})
            else:
                await self.app(scope, receive, send)
            return

        started = False

        async def no_cache(message):
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                MutableHeaders(scope=message)["Cache-Control"] = "no-store"
            await send(message)

        try:
            status = reject(scope)
            if status is None:
                await self.app(scope, receive, no_cache)
                return
        except (sqlite3.Error, HTTPException, RuntimeError, OSError):
            if started:
                raise
            status = 503
        await JSONResponse({}, status)(scope, receive, no_cache)


remote.add_middleware(PrivateListener)


@remote.post(PREFIX + "pair")
async def pair(request: Request):
    body = await small(request)
    with store.database() as db:
        result = exchange(db, body)
    if result is None:
        raise HTTPException(401)
    return result


def authenticate(db, h):
    scope = identity(db)
    auth = h.getlist("authorization")
    if len(auth) != 1 or not re.fullmatch(r"Bearer [\w-]{43}", auth[0]):
        raise HTTPException(401)
    row = db.execute(
        """SELECT device,registration FROM sync_devices WHERE active=1
        AND token_hash=? AND deployment=? AND dataset=? AND epoch=?""",
        (sha(auth[0][7:]), scope["deployment"], scope["dataset"], scope["epoch"]),
    ).fetchone()
    if not row:
        raise HTTPException(401)
    cursor = db.execute(
        "SELECT coalesce(max(seq),0) FROM sync_changes WHERE dataset=? AND epoch=?",
        journal.scope(db),
    ).fetchone()[0]
    return {"scope": scope, "device": row[0], "registration": row[1], "cursor": cursor}


@remote.get(PREFIX + "status")
async def status(request: Request):
    with store.database(write=False) as db:
        info = authenticate(db, request.headers)
        if incremental():
            info["incremental"] = True
        return info


def snapshot(db, info):
    chunks = []
    chunk = []
    size = 0
    total = 0
    for kind in MODELS:
        live = 0
        for key, rev, deleted, parent, seq, raw, expected in db.execute(
            f"""
            SELECT r.id,r.revision,r.deleted,r.parent,r.last_seq,t.doc,r.doc_hash
            FROM sync_records r LEFT JOIN {kind} t ON r.id=t.id
            WHERE r.dataset=? AND r.epoch=? AND r.kind=? ORDER BY t.rowid,r.id""",
            (*journal.scope(db), kind),
        ):
            if bool(deleted) != (raw is None):
                raise HTTPException(409)
            document = None if deleted else domain.document(kind, json.loads(raw))
            if journal.digest(document) != expected:
                raise HTTPException(409)
            live += int(not deleted)
            entry = journal.canonical(
                {
                    "table": kind,
                    "id": key,
                    "revision": rev,
                    "deleted": bool(deleted),
                    "parent": parent,
                    "sequence": seq,
                    "document": document,
                }
            )
            if chunk and size + len(entry) > 524288:
                chunks.append("[" + ",".join(chunk) + "]")
                chunk = []
                size = 0
            total += len(entry)
            if total > 64 * 1024**2:
                raise HTTPException(413)
            chunk.append(entry)
            size += len(entry)
        if live != db.execute(f"SELECT count(*) FROM {kind}").fetchone()[0]:
            raise HTTPException(409)
    chunks.append("[" + ",".join(chunk) + "]")
    header = dict(
        **info,
        snapshot=journal.uid(),
        count=len(chunks),
        records=db.execute(
            "SELECT count(*) FROM sync_records WHERE dataset=? AND epoch=?",
            journal.scope(db),
        ).fetchone()[0],
        digest=sha("".join(map(sha, chunks))),
    )
    return header, chunks


@remote.get(PREFIX + "snapshot")
async def download(request: Request):
    with store.database() as db:
        info = authenticate(db, request.headers)
        now = time.monotonic()
        key = request.headers.get("x-page")
        if key is None:
            header, chunks = snapshot(db, info)
            index = 0
            expiry = now + 300
            pages.clear()
        else:
            item = pages.pop(key, None)
            if not item:
                raise HTTPException(410)
            header, chunks, index, expiry = item
            if expiry <= now or any(
                header[k] != info[k] for k in ("registration", "scope", "device")
            ):
                raise HTTPException(410)
        next_key = None
        if index + 1 < len(chunks):
            next_key = secrets.token_urlsafe(32)
            pages[next_key] = (header, chunks, index + 1, expiry)
            asyncio.get_running_loop().call_later(
                max(0, expiry - time.monotonic()), pages.pop, next_key, None
            )
        return {
            "header": header,
            "index": index,
            "data": chunks[index],
            "next": next_key,
        }


@remote.get(PREFIX + "changes")
async def changes(request: Request):
    raw = request.scope["query_string"]
    after, through = (int(field.split(b"=")[1]) for field in raw.split(b"&"))
    with store.database(write=False) as db:
        info = authenticate(db, request.headers)
        if max(after, through) > sync_contract.SAFE:
            raise HTTPException(409, "Unsafe cursor")
        data = sync.changes(db, info, after, through)
    return sync.json_response(data)


def exchange_request(request, body, service, write):
    try:
        with store.database(write=write) as db:
            info = authenticate(db, request.headers)
            return service(db, info, body)
    except (ValueError, TypeError, KeyError, OverflowError, RecursionError):
        raise HTTPException(400, "Invalid exchange request") from None


async def receive(request, service, *, limit, write):
    # Reject unknown credentials before buffering. Recheck under the transaction
    # lock after the body arrives because the registration may have been revoked.
    with store.database(write=False) as db:
        authenticate(db, request.headers)
    body = await sync.read_request(request, limit)
    raw = exchange_request(request, body, service, write)
    return sync.json_response(raw)


@remote.post(PREFIX + "push")
async def push(request: Request):
    return await receive(request, sync.push, limit=sync.EXCEPTION_BYTES, write=True)


@remote.post(PREFIX + "ack")
async def ack(request: Request):
    return await receive(
        request, sync.acknowledge, limit=sync.ORDINARY_BYTES, write=False
    )
