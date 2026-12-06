import hashlib
import json
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from .models import MODELS

ROOT = Path(os.environ.get("TRACKER_DATA", "data")).resolve()
# Links are generated from validated JSON so document and relational keys stay in sync.
LINKS = {
    "components": ("subject", "subjects"),
    "topics": ("subject", "subjects"),
    "exams": ("subject", "subjects"),
    "papers": ("component", "components"),
    **{k: ("paper", "papers") for k in ("attempts", "thresholds", "attachments")},
}
UNIQUE = {
    "subjects": ["code"],
    "components": ["subject", "name", "variant"],
    "topics": ["subject", "version", "name"],
    "papers": ["component", "year", "session"],
    "thresholds": ["paper"],
}


@contextmanager
def database():
    ROOT.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(ROOT / "tracker.sqlite3", timeout=20)
    try:
        db.execute("pragma foreign_keys=on")
        db.execute("begin immediate")
        yield db
        db.commit()
    finally:
        db.close()


def initialize():
    with database() as db:
        version = db.execute("pragma user_version").fetchone()[0]
        if version == 1:
            return
        if version:
            raise RuntimeError("Unsupported database version")
        for k in MODELS:
            constraint = ""
            if k in LINKS:
                field, target = LINKS[k]
                constraint = f", parent text generated always as (json_extract(doc,'$.{field}')) stored references {target}(id)"
            db.execute(
                f"create table {k}(id text primary key, doc text not null check(json_valid(doc)){constraint})"
            )
            if k in UNIQUE:
                expr = ",".join(
                    f"json_extract(doc,'$.{f}') collate nocase" for f in UNIQUE[k]
                )
                db.execute(f"create unique index unique_{k} on {k}({expr})")
        for code, name in [
            ("9709", "Mathematics"),
            ("9702", "Physics"),
            ("9701", "Chemistry"),
            ("9231", "Further Mathematics"),
            ("9618", "Computer Science"),
        ]:
            save(
                db,
                "subjects",
                {
                    "id": str(uuid5(NAMESPACE_URL, "cie-tracker/subject/" + code)),
                    "code": code,
                    "name": name,
                },
            )
        db.execute("pragma user_version=1")


def save(db, kind, data):
    model = MODELS[kind].model_validate(data)
    if kind == "attempts":
        for topic in {str(r.topic) for r in model.rows if r.topic}:
            if not db.execute(
                "select 1 from topics t join papers p join components c on c.id=p.parent where p.id=? and t.id=? and c.parent=t.parent",
                (str(model.paper), topic),
            ).fetchone():
                raise ValueError("Choose a topic from the paper’s subject")
    doc = model.model_dump_json()
    db.execute(
        f"insert into {kind}(id,doc) values(?,?) on conflict(id) do update set doc=excluded.doc",
        (str(model.id), doc),
    )
    return json.loads(doc)


def snapshot(db):
    return {
        k: [json.loads(r[0]) for r in db.execute(f"select doc from {k} order by rowid")]
        for k in MODELS
    }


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
    return {
        "revision": hashlib.sha256(
            json.dumps([row[0], dependents]).encode()
        ).hexdigest(),
        "completed": sum(a["status"] == "Completed" for a in attempts),
        "drafts": sum(a["status"] == "Draft" for a in attempts),
        "questions": len(rows),
        "mistakes": sum(bool(r["note"] or r["category"]) for r in rows),
        "thresholds": len(dependents["thresholds"]),
        "attachments": len(dependents["attachments"]),
    }
