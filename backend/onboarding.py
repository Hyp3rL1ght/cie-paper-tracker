"""Workspace-local desktop setup state and verified exam choices."""

import json
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from . import journal, syllabus
from .models import Session


# The cover of each bundled Cambridge source lists its series. Further
# Mathematics and Computer Science list June and November only.
def series_for(code):
    regular = ["May/Jun", "Oct/Nov"]
    return regular if code in {"9231", "9618"} else ["Feb/Mar", *regular]


class SubjectSetup(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(pattern=r"^[0-9]{4}$")
    year: Annotated[int, Field(strict=True, ge=1950, le=2200)]
    stage: Literal["AS", "A2", "A"]
    papers: list[Annotated[int, Field(strict=True, ge=1, le=6)]] = Field(
        min_length=1, max_length=6
    )
    series: Session | None = None


class SetupRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    epoch: UUID
    subjects: list[SubjectSetup] = Field(
        min_length=1, max_length=len(syllabus.CATALOGUE["names"])
    )


class SkipRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    epoch: UUID


def schema(db):
    db.execute("""CREATE TABLE workspace_onboarding(
        id INTEGER PRIMARY KEY CHECK(id=1),
        status TEXT NOT NULL CHECK(status IN ('fresh','skipped','completed','existing')),
        subjects TEXT NOT NULL CHECK(json_valid(subjects))
    )""")


def save(db, status, subjects=()):
    db.execute(
        "INSERT OR REPLACE INTO workspace_onboarding VALUES (1,?,?)",
        (status, json.dumps(list(subjects), sort_keys=True)),
    )


def metadata(db):
    row = db.execute(
        "SELECT status,subjects FROM workspace_onboarding WHERE id=1"
    ).fetchone()
    return (
        {"status": row[0], "subjects": json.loads(row[1])}
        if row
        else {
            "status": "fresh",
            "subjects": [],
        }
    )


def official_papers(entry, code, stage, papers):
    if code in syllabus.OPTIONAL_PRACTICAL and 3 not in papers:
        for route in entry["routes"].get(stage, []):
            if [paper for paper in route if paper != 3] == papers:
                return route
    syllabus.check_route(entry, stage, papers)
    return papers


def validate_subjects(subjects):
    codes = [selection.code for selection in subjects]
    if len(codes) != len(set(codes)):
        raise ValueError("Configure each subject only once.")
    for selection in subjects:
        name = syllabus.CATALOGUE["names"].get(selection.code, selection.code)
        try:
            entry = syllabus.edition_for(selection.code, selection.year)
            official_papers(entry, selection.code, selection.stage, selection.papers)
            if selection.series and selection.series not in series_for(selection.code):
                raise ValueError("Choose a series offered by this syllabus.")
        except ValueError as error:
            raise ValueError(f"{name} · {error}") from error
    return [
        selection.model_dump()
        for selection in sorted(subjects, key=lambda selection: selection.code)
    ]


def validate_backup(payload):
    if (
        not isinstance(payload, dict)
        or set(payload) != {"status", "subjects"}
        or payload["status"] not in ("fresh", "skipped", "existing", "completed")
        or not isinstance(payload["subjects"], list)
    ):
        raise ValueError("Invalid workspace setup metadata.")
    subjects = payload["subjects"]
    if payload["status"] == "completed":
        if not 1 <= len(subjects) <= len(syllabus.CATALOGUE["names"]):
            raise ValueError("Completed setup needs at least one subject.")
        validate_subjects(
            [SubjectSetup.model_validate(subject) for subject in subjects]
        )
    elif subjects:
        raise ValueError("Unexpected subjects in workspace setup metadata.")


def status(db):
    saved = metadata(db)["status"]
    if saved in ("fresh", "skipped"):
        # The journal includes tombstones, so deleting study records cannot
        # turn a used workspace into a first-run workspace.
        dataset, epoch = journal.scope(db)
        if db.execute(
            "SELECT 1 FROM sync_records WHERE dataset=? AND epoch=? LIMIT 1",
            (dataset, epoch),
        ).fetchone():
            return "existing"
    return saved


def options():
    return {
        "subjects": {
            code: {
                "name": name,
                "years": {
                    year: {
                        "sourceYears": source["years"],
                        "revision": source["revision"],
                        "routes": syllabus.edition_for(code, year)["routes"],
                    }
                    for entry in syllabus.CATALOGUE["subjects"][code]
                    for source in entry["sources"]
                    for year in source["years"]
                },
                "series": series_for(code),
                "optionalPractical": code in syllabus.OPTIONAL_PRACTICAL,
                "paperTitles": {
                    int(paper): data["title"]
                    for paper, data in syllabus.ASSESSMENTS.get(code, {})
                    .get("papers", {})
                    .items()
                }
                or syllabus.PAPER_TITLES[code],
                "variantReferenceYear": syllabus.ASSESSMENTS.get(code, {}).get(
                    "variantReferenceYear"
                )
                or syllabus.REFERENCE_COMPONENTS[code]["year"],
            }
            for code, name in syllabus.CATALOGUE["names"].items()
        },
    }
