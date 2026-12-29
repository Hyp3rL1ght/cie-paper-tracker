"""Version-one document schema and validation shared by staging and live writes."""

import json
from uuid import NAMESPACE_URL, uuid5

from .models import MODELS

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


def schema(db):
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


def create_v1(db):
    """Reproduce the original seeded v1 workspace for compatibility tests."""
    schema(db)
    for code, name in [
        ("9709", "Mathematics"),
        ("9702", "Physics"),
        ("9701", "Chemistry"),
        ("9231", "Further Mathematics"),
        ("9618", "Computer Science"),
    ]:
        insert(
            db,
            "subjects",
            {
                "id": str(uuid5(NAMESPACE_URL, "cie-tracker/subject/" + code)),
                "code": code,
                "name": name,
            },
        )


def document(kind, data):
    return MODELS[kind].model_validate(data).model_dump(mode="json")


class RelationshipConflict(ValueError):
    pass


def check_topics(db, kind, item):
    if kind != "attempts":
        return
    for topic in {r["topic"] for r in item["rows"] if r["topic"]}:
        if not db.execute(
            """select 1 from topics t join papers p join components c on c.id=p.parent
               where p.id=? and t.id=? and c.parent=t.parent""",
            (item["paper"], topic),
        ).fetchone():
            raise RelationshipConflict("Choose a topic from the paper’s subject")


def insert(db, kind, data):
    """Only for empty v1 tables and isolated restore staging."""
    model = MODELS[kind].model_validate(data)
    item = model.model_dump(mode="json")
    check_topics(db, kind, item)
    db.execute(
        f"insert into {kind}(id,doc) values(?,?)",
        (item["id"], model.model_dump_json()),
    )
    return item


def protect_links(db, kind, old, new):
    keys = {
        "components": ["subject", "name", "variant"],
        "papers": ["component", "year", "session"],
        "subjects": ["code"],
        "topics": ["subject"],
    }
    if new and all(old[k] == new[k] for k in keys.get(kind, ())):
        return
    if (
        kind == "topics"
        and db.execute(
            "select 1 from attempts,json_each(doc,'$.rows') r where json_extract(r.value,'$.topic')=? limit 1",
            (old["id"],),
        ).fetchone()
    ):
        raise RelationshipConflict("This topic has linked questions")
    if new and any(
        db.execute(
            f"select 1 from {child} where parent=? limit 1", (old["id"],)
        ).fetchone()
        for child, (_, parent) in LINKS.items()
        if parent == kind
    ):
        raise RelationshipConflict("This identity is in use. Create a separate record.")


def snapshot(db):
    return {
        k: [json.loads(r[0]) for r in db.execute(f"select doc from {k} order by rowid")]
        for k in MODELS
    }
