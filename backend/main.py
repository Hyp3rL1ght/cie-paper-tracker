import csv
import hashlib
import hmac
import json
import os
import re
import sqlite3
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
from urllib.parse import quote
from uuid import UUID, uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from . import (
    appearance,
    cambridge,
    domain,
    journal,
    onboarding,
    recovery,
    store,
    syllabus,
    transfer,
    workspace,
)
from .models import MODELS


@asynccontextmanager
async def lifespan(app):
    if os.getenv("PAIR_DEPLOYMENT"):
        pairing.config()
    store.initialize()
    yield


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
if os.getenv("PAIR_DEPLOYMENT"):
    from . import pairing

    pairing.install_admin(app)
LOCAL_HOST = re.compile(r"(?:localhost|127\.0\.0\.1)(?::[0-9]{1,5})?")
TAILSCALE_HOST = os.getenv("TRACKER_TAILSCALE_HOST", "")
TAILSCALE_ORIGIN = os.getenv("TRACKER_TAILSCALE_ORIGIN", "")
if TAILSCALE_HOST or TAILSCALE_ORIGIN:
    dns_label = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
    if (
        not re.fullmatch(rf"{dns_label}\.{dns_label}\.ts\.net", TAILSCALE_HOST)
        or TAILSCALE_ORIGIN != f"https://{TAILSCALE_HOST}"
    ):
        raise RuntimeError(
            "Set TRACKER_TAILSCALE_HOST to an exact Tailscale Serve hostname and "
            "TRACKER_TAILSCALE_ORIGIN to its HTTPS origin without a trailing slash."
        )


@app.middleware("http")
async def guards(request: Request, call_next):
    hosts = request.headers.getlist("host")
    host = hosts[0].lower() if len(hosts) == 1 else ""
    if LOCAL_HOST.fullmatch(host):
        expected_origin = f"http://{host}"
    elif TAILSCALE_HOST and host in (TAILSCALE_HOST, f"{TAILSCALE_HOST}:443"):
        # Serve terminates TLS, so the backend connection itself is HTTP.
        expected_origin = TAILSCALE_ORIGIN
    else:
        return JSONResponse({"detail": "Invalid host header"}, 400)

    origins = request.headers.getlist("origin")
    if origins and origins != [expected_origin]:
        return JSONResponse({"detail": "Same-origin tracker requests only"}, 403)
    if request.method not in ("GET", "HEAD") and request.headers.getlist(
        "x-tracker"
    ) != ["local"]:
        return JSONResponse({"detail": "Tracker request header required"}, 403)
    response = await call_next(request)
    response.headers.update(
        {
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
            "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'",
        }
    )
    if request.url.path.startswith("/api"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(csv.Error)
@app.exception_handler(ValueError)
async def invalid(request, exc):
    message = str(exc)
    if hasattr(exc, "errors"):
        message = " · ".join(
            f"{'.'.join(map(str, e['loc']))} {e['msg']}".strip() for e in exc.errors()
        )
    return JSONResponse({"detail": message}, 422)


@app.exception_handler(sqlite3.IntegrityError)
async def constraint(request, exc):
    detail = (
        "This record already exists"
        if "UNIQUE" in str(exc)
        else "A linked record is missing or still in use"
    )
    return JSONResponse({"detail": detail}, 409)


def state():
    with store.database() as db:
        return store.snapshot(db)


@app.get("/api/state")
def state_with_versions():
    with store.database(write=False) as db:
        dataset, epoch = journal.scope(db)
        versions = {
            f"{kind}/{key}": record_version(epoch, revision)
            for kind, key, revision in db.execute(
                """SELECT kind,id,revision FROM sync_records WHERE dataset=? AND epoch=? AND deleted=0""",
                (dataset, epoch),
            )
        }
        snapshot = store.snapshot(db)
        disabled = set(syllabus.disabled_practicals(db))
        practical_subjects = {
            row["subject"] for row in snapshot["components"] if row["name"] == "3"
        }
        return dict(
            snapshot,
            _deleteVersions=versions,
            _syllabusTopicViews=syllabus.topic_views(db),
            _practicalTracking={
                subject["id"]: subject["id"] in practical_subjects
                and subject["id"] not in disabled
                for subject in snapshot["subjects"]
                if subject["code"] in syllabus.OPTIONAL_PRACTICAL
            },
            _onboarding={"status": onboarding.status(db), "epoch": epoch},
            _workspace=workspace.details(db, store.ROOT, epoch),
        )


@app.get("/appearance.js")
def preload_appearance():
    return Response(
        f"document.documentElement.dataset.appearance = {json.dumps(appearance.read())};",
        media_type="text/javascript",
        headers={"Cache-Control": "no-store"},
    )


class AppearancePreference(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: appearance.Mode


@app.put("/api/appearance")
def set_appearance(request: AppearancePreference):
    try:
        appearance.save(request.mode)
    except OSError as error:
        raise HTTPException(
            503, "Unable to save the desktop appearance preference."
        ) from error
    return {"mode": request.mode}


class WorkspaceName(BaseModel):
    model_config = ConfigDict(extra="forbid")
    epoch: UUID
    name: str | None = Field(max_length=80)


@app.put("/api/workspace/name")
def rename_workspace(request: WorkspaceName):
    with store.database() as db:
        _, epoch = journal.scope(db)
        if str(request.epoch) != epoch:
            raise HTTPException(
                409, "The workspace changed. Reload Settings and try again."
            )
        workspace.save_name(db, request.name)
        return workspace.details(db, store.ROOT, epoch)


def record_version(epoch, revision):
    return f"{epoch}.{revision}"


class SyllabusSelection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    year: int = Field(ge=1950, le=2200)
    stage: Literal["AS", "A2", "A"]
    papers: list[int] = Field(min_length=1, max_length=6)


class SyllabusApply(SyllabusSelection):
    revision: str = Field(max_length=64)
    choices: dict[str, UUID] = Field(default_factory=dict, max_length=500)
    addComponents: bool = False


@app.get("/api/syllabus")
def syllabus_options():
    with store.database(write=False) as db:
        return {
            "names": syllabus.CATALOGUE["names"],
            "subjects": {
                code: [
                    {
                        key: entry[key]
                        for key in ("years", "edition", "routes", "sources")
                    }
                    for entry in editions
                ]
                for code, editions in syllabus.CATALOGUE["subjects"].items()
            },
            "selections": syllabus.metadata(db)["selections"],
            "assessments": syllabus.ASSESSMENTS,
        }


@app.post("/api/syllabus/{subject}/preview")
def preview_syllabus(subject: UUID, selection: SyllabusSelection):
    with store.database(write=False) as db:
        return syllabus.preview(db, str(subject), **selection.model_dump())


@app.post("/api/syllabus/{subject}/apply")
def apply_syllabus(subject: UUID, request: SyllabusApply):
    uid = str(subject)
    with store.database() as db:
        plan = syllabus.preview(db, uid, request.year, request.stage, request.papers)
        if plan["revision"] != request.revision:
            raise HTTPException(409, "Topics changed. Preview the syllabus again.")
        return apply_syllabus_plan(db, plan, request.choices, request.addComponents)


def apply_syllabus_plan(db, plan, choices, add_components):
    uid = plan["subject"]
    edition = plan["edition"]
    catalogue = {node["key"]: node for node in syllabus.EDITIONS[edition][1]["topics"]}
    syllabus.save_selection(
        db, uid, plan["year"], plan["stage"], edition, plan["papers"]
    )
    allowed = {
        row["node"]: {t["id"] for t in row.get("candidates", [])}
        for row in plan["rows"]
    }
    if any(
        str(topic) not in allowed.get(node, set()) for node, topic in choices.items()
    ):
        raise ValueError("Choose an existing topic offered in the review.")
    added = linked = unresolved = 0
    for row in plan["rows"]:
        node = row["node"]
        if row["action"] == "present":
            continue
        topic = row.get("topic") or choices.get(node)
        if row["action"] == "add":
            topic = str(uuid4())
            store.save(
                db,
                "topics",
                {
                    "id": topic,
                    "subject": uid,
                    "name": syllabus.record_name(catalogue[node]),
                    "version": edition,
                },
            )
            added += 1
        elif topic:
            linked += 1
        else:
            unresolved += 1
            continue
        db.execute(
            "INSERT INTO syllabus_links VALUES (?,?,?,?)",
            (uid, edition, node, str(topic)),
        )
    result = {"added": added, "linked": linked, "unresolved": unresolved}
    if add_components:
        code = syllabus.EDITIONS[edition][0]
        components = list(
            syllabus.missing_components(
                db,
                uid,
                code,
                plan["trackedPapers"],
                year=plan["year"],
                stage=plan["stage"],
            )
        )
        for component in components:
            store.save(db, "components", {"id": str(uuid4()), **component})
        result["componentsAdded"] = len(components)
    return result


@app.get("/api/onboarding")
def onboarding_options():
    return onboarding.options()


def setup_status(db, epoch):
    if str(epoch) != journal.scope(db)[1]:
        raise HTTPException(
            409, "The workspace changed. Reload it before running setup."
        )
    return onboarding.status(db)


@app.post("/api/onboarding/skip")
def skip_onboarding(request: onboarding.SkipRequest):
    with store.database() as db:
        if setup_status(db, request.epoch) not in ("fresh", "skipped"):
            raise HTTPException(
                409, "This workspace already has data. Manage subjects in Settings."
            )
        onboarding.save(db, "skipped")
    return {"status": "skipped"}


@app.post("/api/onboarding/finish")
def finish_onboarding(request: onboarding.SetupRequest):
    subjects = onboarding.validate_subjects(request.subjects)
    with store.database() as db:
        status = setup_status(db, request.epoch)
        if status == "completed" and onboarding.metadata(db)["subjects"] == subjects:
            return {"status": "completed"}
        if status not in ("fresh", "skipped"):
            raise HTTPException(
                409, "This workspace already has data. Manage subjects in Settings."
            )
        for selection in subjects:
            code = selection["code"]
            uid = str(uuid4())
            store.save(
                db,
                "subjects",
                {"id": uid, "code": code, "name": syllabus.CATALOGUE["names"][code]},
            )
            papers = selection["papers"]
            year, stage = selection["year"], selection["stage"]
            entry = syllabus.edition_for(code, year)
            if code in syllabus.OPTIONAL_PRACTICAL:
                syllabus.set_practical(db, uid, 3 in papers)
            route = onboarding.official_papers(entry, code, stage, papers)
            plan = syllabus.preview(db, uid, year, stage, route)
            apply_syllabus_plan(db, plan, {}, True)
        onboarding.save(db, "completed", subjects)
    return {"status": "completed"}


class PracticalPreference(BaseModel):
    model_config = ConfigDict(extra="forbid")
    epoch: UUID
    enabled: bool = Field(strict=True)


@app.put("/api/subjects/{subject}/practical")
def change_practical(subject: UUID, request: PracticalPreference):
    uid = str(subject)
    with store.database() as db:
        if str(request.epoch) != journal.scope(db)[1]:
            raise HTTPException(
                409, "The workspace changed. Reload Settings and try again."
            )
        code = syllabus.subject_code(db, uid)
        if code not in syllabus.OPTIONAL_PRACTICAL:
            raise ValueError(
                "Paper 3 tracking is only configurable for Biology, Chemistry and Physics."
            )
        syllabus.set_practical(db, uid, request.enabled)
        if request.enabled:
            selections = [
                (year, stage, json.loads(papers))
                for year, stage, papers in db.execute(
                    "SELECT year,stage,papers FROM syllabus_selections WHERE subject=? ORDER BY year,stage",
                    (uid,),
                )
            ]
            applicable = [
                (year, stage, papers)
                for year, stage, papers in selections
                if 3 in papers
            ]
            for year, stage, papers in applicable:
                plan = syllabus.preview(db, uid, year, stage, papers, only={3})
                apply_syllabus_plan(db, plan, {}, True)
            if not applicable:
                year = max(
                    year
                    for entry in syllabus.CATALOGUE["subjects"][code]
                    for year in entry["years"]
                )
                for component in syllabus.missing_components(
                    db, uid, code, [3], year=year, stage="AS"
                ):
                    store.save(db, "components", {"id": str(uuid4()), **component})
    return {"enabled": request.enabled}


@app.get("/api/syllabus/papers/{paper}")
def syllabus_for_paper(paper: UUID):
    with store.database(write=False) as db:
        key = str(paper)
        result = {"topics": syllabus.paper_topics(db, key)}
        maximum = syllabus.paper_maximum(db, key)
        if maximum is not None:
            result["maximum"] = maximum
        return result


@app.put("/api/records/{kind}/{uid}")
def write(kind: str, uid: UUID, body: dict, response: Response = None):
    if kind not in MODELS or kind == "attachments" or body.get("id") != str(uid):
        raise ValueError("Invalid record identity")
    with store.database() as db:
        previous = body.pop("_previous", None)
        row = db.execute(f"select doc from {kind} where id=?", (str(uid),)).fetchone()
        if previous is not None:
            previous = MODELS[kind].model_validate(previous).model_dump(mode="json")
        if (
            MODELS[kind].model_validate_json(row[0]).model_dump(mode="json")
            if row
            else None
        ) != previous:
            raise HTTPException(
                409, "Record changed. Reload the page before editing again."
            )
        document = store.save(db, kind, body)
        if response is not None:
            rev, _ = journal.version(db, kind, str(uid))
            response.headers["X-Tracker-Revision"] = record_version(
                journal.scope(db)[1], rev
            )
        return document


@app.delete("/api/records/{kind}/{uid}")
def delete(kind: str, uid: UUID, confirm: bool = False, revision: str | None = None):
    if kind not in MODELS or not confirm:
        raise ValueError("Confirm deletion")
    if kind == "papers":
        raise ValueError("Preview and confirm deletion from the paper detail")
    with store.database() as db:
        rev, deleted = journal.version(db, kind, str(uid))
        if revision is None:
            raise HTTPException(428, "Reload the record and confirm deletion again.")
        if not rev or deleted or revision != record_version(journal.scope(db)[1], rev):
            raise HTTPException(409, "Record changed. Reload the page before deleting.")
        removed = (
            [
                r[0]
                for r in db.execute(
                    "select json_extract(doc,'$.digest') from attachments where id=?",
                    (str(uid),),
                )
            ]
            if kind == "attachments"
            else []
        )
        journal.apply(db, [journal.Change(kind, str(uid), None, rev)])
    transfer.release_unused(removed)
    return {"deleted": True}


@app.post("/api/papers/{uid}/thresholds/fetch")
def fetch_thresholds(uid: UUID):
    result = cambridge.fetch(str(uid))
    if result["status"] == "missing":
        raise HTTPException(404, "Paper no longer exists")
    return result


@app.get("/api/papers/{uid}/deletion")
def preview_paper_deletion(uid: UUID):
    with store.database() as db:
        preview = store.paper_deletion(db, str(uid))
        if preview is None:
            raise HTTPException(404, "Paper no longer exists")
        return preview


@app.delete("/api/papers/{uid}")
def delete_paper(uid: UUID, revision: str):
    paper = str(uid)
    with store.database() as db:
        preview = store.paper_deletion(db, paper)
        if preview is None:
            raise HTTPException(404, "Paper no longer exists")
        if revision != preview["revision"]:
            raise HTTPException(
                409, "Paper data changed. Review the updated counts before deleting."
            )
        removed = [
            digest
            for (digest,) in db.execute(
                "select json_extract(doc,'$.digest') from attachments where parent=?",
                (paper,),
            )
        ]
        children = [
            journal.Change(kind, key, None)
            for kind in store.PAPER_DEPENDENTS
            for (key,) in db.execute(
                f"select id from {kind} where parent=? order by id", (paper,)
            )
        ]
        journal.apply(db, [*children, journal.Change("papers", paper, None)])
    transfer.release_unused(removed)
    return {"deleted": True}


async def read_limited(request, limit):
    buf = bytearray()
    async for chunk in request.stream():
        if len(buf) + len(chunk) > limit:
            raise HTTPException(413, "File exceeds size limit")
        buf.extend(chunk)
    return bytes(buf)


@app.post("/api/pdf/{paper}")
async def upload(paper: UUID, role: str, name: str, request: Request):
    raw = await read_limited(request, 20 * 1024 * 1024)
    if not raw.startswith(b"%PDF-"):
        raise ValueError("Choose a PDF file")
    with store.database() as db:
        if not db.execute("select 1 from papers where id=?", (str(paper),)).fetchone():
            raise ValueError("Choose an existing paper")
        item = domain.document(
            "attachments",
            {
                "id": str(uuid4()),
                "paper": str(paper),
                "role": role,
                "name": Path(name).name,
                "digest": hashlib.sha256(raw).hexdigest(),
            },
        )
        transfer.put_blob(raw)
        return store.save(db, "attachments", item)


@app.get("/api/pdf/{uid}")
def download(uid: UUID):
    with store.database() as db:
        row = db.execute(
            "select doc from attachments where id=?", (str(uid),)
        ).fetchone()
        if not row:
            raise HTTPException(404)
        a = json.loads(row[0])
        return Response(
            (store.ROOT / "attachments" / a["digest"]).read_bytes(),
            headers={
                "Content-Disposition": "attachment; filename*=UTF-8''"
                + quote(a["name"], safe="")
            },
            media_type="application/octet-stream",
        )


@app.get("/api/export/{fmt}")
def export(fmt: str):
    with store.database() as db:
        if fmt not in ("csv", "json"):
            raise HTTPException(404)
        content = (
            transfer.export_csv(db) if fmt == "csv" else json.dumps(transfer.backup(db))
        )
        return Response(
            content,
            headers={
                "Content-Disposition": f'attachment; filename="cie-tracker.{fmt}"'
            },
            media_type="text/csv" if fmt == "csv" else "application/json",
        )


@app.post("/api/import/{fmt}")
async def ingest(fmt: str, request: Request, apply: bool = False):
    raw = await read_limited(
        request, int(os.environ.get("TRACKER_IMPORT_MIB", "256")) * 1024 * 1024
    )
    removed = []
    token = None
    with store.database() as db:
        if fmt == "thresholds":
            stats = transfer.import_thresholds(db, raw.decode("utf-8-sig"))
        elif fmt == "csv":
            if apply:
                stats = transfer.import_csv(
                    db, raw.decode(), review=request.cookies.get("csv-review")
                )
            else:
                stats, token = transfer.import_csv(db, raw.decode(), preview=True)
        elif fmt == "json":
            if apply:
                removed = [
                    r[0]
                    for r in db.execute(
                        "select json_extract(doc,'$.digest') from attachments"
                    )
                ]
            stats = transfer.restore(db, json.loads(raw), apply)
        else:
            raise HTTPException(404)
        if not apply:
            db.rollback()
    transfer.release_unused(removed)
    if fmt == "json" and apply:
        with store.database() as db:
            recovery.verify(db, store.ROOT, len(store.MIGRATIONS))
    if fmt == "csv":
        response = JSONResponse(stats)
        if token:
            response.set_cookie(
                "csv-review",
                token,
                max_age=transfer.REVIEW_SECONDS,
                path="/api/import/csv",
                httponly=True,
                samesite="strict",
                secure=request.url.scheme == "https",
            )
        else:
            response.delete_cookie("csv-review", path="/api/import/csv")
        return response
    return stats


@app.get("/api/desktop/instance")
async def desktop_instance():
    instance = getattr(app.state, "desktop_instance", None)
    if instance is None:
        raise HTTPException(404)
    return instance


@app.post("/api/desktop/instance")
async def desktop_shutdown(request: Request):
    control = getattr(app.state, "desktop_control", None)
    if control is None:
        raise HTTPException(404)
    token, shutdown = control
    authorization = request.headers.getlist("authorization")
    if len(authorization) != 1 or not hmac.compare_digest(
        authorization[0].encode(), f"Bearer {token}".encode()
    ):
        raise HTTPException(403)
    shutdown()
    return app.state.desktop_instance


frontend = Path(os.environ.get("TRACKER_FRONTEND_DIR", "dist")).resolve()
if frontend.is_dir():
    app.mount("/", StaticFiles(directory=frontend, html=True), name="web")
