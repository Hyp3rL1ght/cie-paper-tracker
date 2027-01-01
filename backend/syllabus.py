"""Offline syllabus catalogue and links to the workspace's existing topic UUIDs."""

import hashlib
import json
import unicodedata
from collections import Counter
from pathlib import Path

CATALOGUE = json.loads(
    Path(__file__).with_name("syllabus_catalogue.json").read_text(encoding="utf-8")
)
ASSESSMENTS = CATALOGUE["assessments"]
OPTIONAL_PRACTICAL = {"9700", "9701", "9702"}
REFERENCE_COMPONENTS = CATALOGUE["referenceComponents"]
PAPER_TITLES = {
    "9709": {
        1: "Pure Mathematics 1",
        2: "Pure Mathematics 2",
        3: "Pure Mathematics 3",
        4: "Mechanics",
        5: "Probability & Statistics 1",
        6: "Probability & Statistics 2",
    },
    "9231": {
        1: "Further Pure Mathematics 1",
        2: "Further Pure Mathematics 2",
        3: "Further Mechanics",
        4: "Further Probability & Statistics",
    },
    "9702": {
        1: "Multiple Choice",
        2: "AS Level Structured Questions",
        3: "Advanced Practical Skills",
        4: "A Level Structured Questions",
        5: "Planning, Analysis and Evaluation",
    },
    "9701": {
        1: "Multiple Choice",
        2: "AS Level Structured Questions",
        3: "Advanced Practical Skills",
        4: "A Level Structured Questions",
        5: "Planning, Analysis and Evaluation",
    },
    "9618": {
        1: "Theory Fundamentals",
        2: "Fundamental Problem-solving and Programming Skills",
        3: "Advanced Theory",
        4: "Practical",
    },
}
EDITIONS = {
    entry["edition"]: (code, entry)
    for code, editions in CATALOGUE["subjects"].items()
    for entry in editions
}


def schema(db):
    db.execute("CREATE UNIQUE INDEX syllabus_topic_subject ON topics(id,parent)")
    db.execute("""CREATE TABLE syllabus_selections(
        subject TEXT REFERENCES subjects(id) ON DELETE CASCADE,
        year INTEGER NOT NULL, stage TEXT NOT NULL,
        edition TEXT NOT NULL, papers TEXT NOT NULL,
        PRIMARY KEY(subject,year,stage)
    ) WITHOUT ROWID""")
    db.execute("""CREATE TABLE syllabus_links(
        subject TEXT NOT NULL, edition TEXT NOT NULL, node TEXT NOT NULL, topic TEXT NOT NULL,
        PRIMARY KEY(subject,edition,node), UNIQUE(subject,edition,topic),
        FOREIGN KEY(topic,subject) REFERENCES topics(id,parent) ON DELETE CASCADE
    ) WITHOUT ROWID""")


def practical_schema(db):
    db.execute("""CREATE TABLE disabled_practicals(
        subject TEXT PRIMARY KEY REFERENCES subjects(id) ON DELETE CASCADE
    ) WITHOUT ROWID""")


def disabled_practicals(db):
    return [
        subject
        for (subject,) in db.execute(
            "SELECT subject FROM disabled_practicals ORDER BY subject"
        )
    ]


def set_practical(db, subject, enabled):
    if enabled:
        db.execute("DELETE FROM disabled_practicals WHERE subject=?", (subject,))
    else:
        db.execute("INSERT OR IGNORE INTO disabled_practicals VALUES (?)", (subject,))


def restore_disabled_practicals(db, subjects):
    if (
        not isinstance(subjects, list)
        or not all(isinstance(subject, str) for subject in subjects)
        or len(subjects) != len(set(subjects))
    ):
        raise ValueError("Invalid practical-paper preferences.")
    for subject in subjects:
        subject_code(db, subject)
        set_practical(db, subject, False)


def find_edition(code, year):
    return next(
        (
            entry
            for entry in CATALOGUE["subjects"].get(code, [])
            if year in entry["years"]
        ),
        None,
    )


def edition_for(code, year):
    if entry := find_edition(code, year):
        return entry
    raise ValueError("No verified syllabus catalogue for this examination year.")


def check_route(entry, stage, papers):
    if papers not in entry["routes"].get(stage, []):
        raise ValueError("Choose an official paper combination for this stage.")


def record_name(node):
    # Keep the stored name distinct for topics with the same title in one edition.
    if node["number"]:
        separator = " " if "." in node["number"] else ". "
        return f"{node['number']}{separator}{node['title']}"
    if node["key"].split("/")[0] in ("p3", "p5"):
        return f"Paper {node['papers'][0]} · {node['title']}"
    if prefix := node.get("recordPrefix"):
        return f"{prefix} · {node['title']}"
    return node["title"]


def display_label(code, node, nodes):
    parent = nodes.get(node["parent"])
    if (
        code not in ("9709", "9231")
        and node["number"]
        and parent
        and parent.get("selectable", True)
    ):
        return f"{node['number']} {node['title']}"
    return node["title"]


def normalized(value):
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def population_topics(entry):
    if entry["edition"].split("-", 1)[0] in ASSESSMENTS:
        return [node for node in entry["topics"] if node.get("selectable", True)]
    nodes = {node["key"]: node for node in entry["topics"]}
    return [
        node
        for node in entry["topics"]
        if node.get("selectable", True)
        and not node.get("populateChildren")
        and (
            node["parent"] is None
            or not nodes[node["parent"]].get("selectable", True)
            or nodes[node["parent"]].get("populateChildren")
        )
    ]


def topic_views(db):
    """Project archived subtopic links onto their main headings without moving tags."""
    views = {}
    for edition, (code, entry) in EDITIONS.items():
        links = db.execute(
            "SELECT subject,node,topic FROM syllabus_links WHERE edition=? ORDER BY subject,node",
            (edition,),
        ).fetchall()
        if not links:
            continue
        nodes = {node["key"]: node for node in entry["topics"]}
        order = {node["key"]: index for index, node in enumerate(entry["topics"])}
        active = {node["key"] for node in population_topics(entry)}
        titles = Counter(nodes[key]["title"] for key in active)
        for subject, key, topic in links:
            node = nodes.get(key)
            if not node:
                continue
            target = node
            while target["key"] not in active and target["parent"] is not None:
                target = nodes[target["parent"]]
            # A historical component tag has no specific child to roll up into.
            historical_group = target["key"] not in active
            if historical_group:
                target = node
            parent = nodes.get(target["parent"])
            views.setdefault(topic, []).append(
                {
                    "group": f"{subject}/{edition}/{target['key']}",
                    "edition": edition,
                    "label": display_label(code, target, nodes),
                    "historicalLabel": display_label(code, node, nodes),
                    "context": parent["title"]
                    if code in ("9709", "9231")
                    and parent
                    and titles[target["title"]] > 1
                    else None,
                    "legacy": key not in active,
                    "historicalGroup": historical_group,
                    "order": order[target["key"]],
                    "years": entry["years"],
                }
            )
    return views


def metadata(db):
    return {
        "selections": [
            {
                "subject": subject,
                "year": year,
                "stage": stage,
                "edition": edition,
                "papers": json.loads(papers),
            }
            for subject, year, stage, edition, papers in db.execute(
                "SELECT * FROM syllabus_selections ORDER BY subject,year,stage"
            )
        ],
        "links": [
            {"subject": subject, "edition": edition, "node": node, "topic": topic}
            for subject, edition, node, topic in db.execute(
                "SELECT * FROM syllabus_links ORDER BY subject,edition,node"
            )
        ],
    }


def subject_code(db, subject):
    row = db.execute(
        "SELECT json_extract(doc,'$.code') FROM subjects WHERE id=?", (subject,)
    ).fetchone()
    if row:
        return row[0]
    raise ValueError("Choose an existing subject.")


def restore_metadata(db, payload):
    if not isinstance(payload, dict) or set(payload) != {"selections", "links"}:
        raise ValueError("Invalid syllabus backup metadata.")
    if not all(isinstance(rows, list) for rows in payload.values()):
        raise ValueError("Invalid syllabus backup rows.")
    for row in payload["selections"]:
        if (
            not isinstance(row, dict)
            or set(row) != {"subject", "year", "stage", "edition", "papers"}
            or not all(
                isinstance(row[key], str) for key in ("subject", "stage", "edition")
            )
            or type(row["year"]) is not int
            or not isinstance(row["papers"], list)
            or not all(type(number) is int for number in row["papers"])
        ):
            raise ValueError("Invalid syllabus selection in backup.")
        entry = edition_for(subject_code(db, row["subject"]), row["year"])
        if entry["edition"] != row["edition"]:
            raise ValueError("Syllabus selection does not match the verified edition.")
        check_route(entry, row["stage"], row["papers"])
        db.execute(
            "INSERT INTO syllabus_selections VALUES (?,?,?,?,?)",
            (
                row["subject"],
                row["year"],
                row["stage"],
                row["edition"],
                json.dumps(row["papers"]),
            ),
        )
    for row in payload["links"]:
        if (
            not isinstance(row, dict)
            or set(row) != {"subject", "edition", "node", "topic"}
            or not all(isinstance(value, str) for value in row.values())
        ):
            raise ValueError("Invalid syllabus link in backup.")
        edition = EDITIONS.get(row["edition"])
        if (
            not edition
            or subject_code(db, row["subject"]) != edition[0]
            or not any(
                node["key"] == row["node"] and node.get("selectable", True)
                for node in edition[1]["topics"]
            )
        ):
            raise ValueError("Unknown syllabus topic in backup.")
        db.execute(
            "INSERT INTO syllabus_links VALUES (?,?,?,?)",
            (row["subject"], row["edition"], row["node"], row["topic"]),
        )


def save_selection(db, subject, year, stage, edition, papers):
    db.execute(
        """INSERT INTO syllabus_selections VALUES (?,?,?,?,?)
        ON CONFLICT(subject,year,stage) DO UPDATE SET edition=excluded.edition,papers=excluded.papers""",
        (subject, year, stage, edition, json.dumps(papers)),
    )


def preview(db, subject, year, stage, papers, *, only=None):
    code = subject_code(db, subject)
    entry = edition_for(code, year)
    check_route(entry, stage, papers)
    tracked = set(papers)
    if only is not None:
        tracked.intersection_update(only)
    if (
        code in OPTIONAL_PRACTICAL
        and db.execute(
            "SELECT 1 FROM disabled_practicals WHERE subject=?", (subject,)
        ).fetchone()
    ):
        tracked.discard(3)
    edition = entry["edition"]
    links = dict(
        db.execute(
            "SELECT node,topic FROM syllabus_links WHERE subject=? AND edition=?",
            (subject, edition),
        )
    )
    topics = [
        json.loads(raw)
        for (raw,) in db.execute(
            "SELECT doc FROM topics WHERE parent=? ORDER BY id", (subject,)
        )
    ]
    occupied = set(links.values())
    if code in ASSESSMENTS or len(CATALOGUE["subjects"][code]) > 1:
        # Keep separately sourced editions selectable without relabelling older tags.
        linked_topics = {
            topic
            for (topic,) in db.execute(
                "SELECT topic FROM syllabus_links WHERE subject=?",
                (subject,),
            )
        }
        topics = [topic for topic in topics if topic["id"] not in linked_topics]
    catalogue = {node["key"]: node for node in entry["topics"]}
    nodes = population_topics(entry)
    # Match a plain title only when it identifies one node in the whole edition.
    titles = [normalized(node["title"]) for node in nodes]
    years = {str(y) for y in entry["years"]} | {edition}
    for source in entry["sources"]:
        first, last = source["years"][0], source["years"][-1]
        years.update(f"{first}{separator}{last}" for separator in ("-", "–"))
    rows = []
    for node in nodes:
        if not tracked.intersection(node["papers"]):
            continue
        name = record_name(node)
        title = normalized(node["title"])
        exact_name = normalized(name)
        numbered_names = {exact_name}
        if node["number"]:
            numbered_names.add(normalized(f"{node['number']} {node['title']}"))
        if existing := links.get(node["key"]):
            row = {"action": "present", "topic": existing}
        else:
            matches = [
                t for t in topics if normalized(t["name"]) in numbered_names | {title}
            ]
            eligible = [t for t in matches if t["id"] not in occupied]
            if (
                len(matches) == len(eligible) == 1
                and eligible[0]["version"].strip() in years
                and (
                    normalized(eligible[0]["name"]) != title or titles.count(title) == 1
                )
            ):
                row = {"action": "link", "topic": eligible[0]["id"]}
            elif matches:
                row = {"action": "review", "candidates": eligible}
            else:
                row = {"action": "add"}
        if node["number"] and catalogue.get(node["parent"], {}).get("populateChildren"):
            row["component"] = node["papers"][0]
        rows.append(
            {"node": node["key"], "label": display_label(code, node, catalogue), **row}
        )
    plan = {
        "subject": subject,
        "year": year,
        "stage": stage,
        "papers": papers,
        "trackedPapers": sorted(tracked),
        "edition": edition,
        "rows": rows,
    }
    plan["revision"] = hashlib.sha256(
        json.dumps(plan, sort_keys=True).encode()
    ).hexdigest()
    return plan


def missing_components(db, subject, code, papers, *, year, stage):
    """Offer paper codes observed in raw component rows, independent of session."""
    assessment = ASSESSMENTS.get(code)
    reference = REFERENCE_COMPONENTS.get(code)
    if not (assessment or reference):
        return
    variants = (
        {key: paper["variants"] for key, paper in assessment["papers"].items()}
        if assessment
        else reference["variants"]
    )
    entry = edition_for(code, year)
    as_papers = {paper for route in entry["routes"]["AS"] for paper in route}
    existing = {
        (name.strip(), variant.strip())
        for name, variant in db.execute(
            """SELECT json_extract(doc,'$.name'),json_extract(doc,'$.variant')
               FROM components WHERE parent=?""",
            (subject,),
        )
    }
    for number in papers:
        for variant in map(str, variants.get(str(number), [])):
            if (str(number), variant) not in existing:
                yield {
                    "subject": subject,
                    "name": str(number),
                    "variant": variant,
                    "stage": "AS" if stage != "A2" and number in as_papers else "A2",
                }


def paper_maximum(db, paper):
    row = db.execute(
        """SELECT json_extract(s.doc,'$.code'), json_extract(p.doc,'$.year'),
                  json_extract(c.doc,'$.name'), json_extract(c.doc,'$.variant')
           FROM papers p JOIN components c ON c.id=p.parent
           JOIN subjects s ON s.id=c.parent WHERE p.id=?""",
        (paper,),
    ).fetchone()
    if row:
        code, year, component, variant = row
        if code in ASSESSMENTS and find_edition(code, year):
            detail = ASSESSMENTS[code]["papers"].get(component)
            if detail and variant in map(str, detail["variants"]):
                return detail["maximum"]
    return None


def paper_topics(db, paper):
    row = db.execute(
        """SELECT json_extract(p.doc,'$.year'), s.id, json_extract(s.doc,'$.code')
           FROM papers p JOIN components c ON c.id=p.parent
           JOIN subjects s ON s.id=c.parent WHERE p.id=?""",
        (paper,),
    ).fetchone()
    if not row:
        return None
    year, subject, code = row
    links = db.execute(
        "SELECT edition,node,topic FROM syllabus_links WHERE subject=?", (subject,)
    ).fetchall()
    if not links:
        return None
    by_key = {(edition, node): topic for edition, node, topic in links}
    linked_editions = {edition for edition, _, _ in links}
    entry = find_edition(code, year)
    if not entry or entry["edition"] not in linked_editions:
        # Old past papers can use the student's configured edition for revision.
        # Prefer the nearest configured year when multiple editions are available.
        entry = next(
            (
                EDITIONS[edition][1]
                for (edition,) in db.execute(
                    """SELECT edition FROM syllabus_selections WHERE subject=?
                       ORDER BY abs(year - ?), year DESC, stage""",
                    (subject, year),
                )
                if edition in linked_editions and EDITIONS[edition][0] == code
            ),
            None,
        )
    eligible = []
    if entry:
        catalogue = {node["key"]: node for node in entry["topics"]}
        for node in population_topics(entry):
            topic = by_key.get((entry["edition"], node["key"]))
            if topic:
                parent = catalogue.get(node["parent"])
                # A native select has one optgroup level. Keep deeper numbered
                # topics in syllabus order under their main topic.
                if code in ASSESSMENTS:
                    while parent and parent["parent"]:
                        parent = catalogue[parent["parent"]]
                eligible.append(
                    {
                        "id": topic,
                        "label": display_label(code, node, catalogue),
                        "parentLabel": display_label(code, parent, catalogue)
                        if parent
                        else None,
                        "parent": parent["key"] if parent else None,
                        "key": node["key"],
                    }
                )
    return {"managed": sorted({topic for _, _, topic in links}), "eligible": eligible}
