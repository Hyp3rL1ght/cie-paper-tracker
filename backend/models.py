from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Text = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)
]
Note = Annotated[str, StringConstraints(max_length=4000)]
Mark = Annotated[float, Field(ge=0, le=100000, allow_inf_nan=False)]
Grade = Literal["A", "B", "C", "D", "E"]
Session = Literal["Feb/Mar", "May/Jun", "Oct/Nov"]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID


class Subject(Record):
    name: Text
    code: Text


class Component(Record):
    subject: UUID
    name: Text
    variant: Text
    stage: Literal["AS", "A2"]


class Topic(Record):
    subject: UUID
    name: Text
    version: Text


class Exam(Record):
    subject: UUID
    name: Text
    day: date


class Paper(Record):
    component: UUID
    year: int = Field(ge=1950, le=2200)
    session: Session


class Threshold(Record):
    paper: UUID
    source: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2048)
    ]
    provenance: Text
    verified: bool
    bounds: dict[Grade, Mark]
    maximum: Annotated[float, Field(gt=0, le=100000, allow_inf_nan=False)] | None = None

    @model_validator(mode="after")
    def ordered(self):
        values = [self.bounds[g] for g in "ABCDE" if g in self.bounds]
        if not values or values != sorted(values, reverse=True):
            raise ValueError("Enter descending boundaries for available grades")
        if self.maximum is not None and max(values) > self.maximum:
            raise ValueError("Grade boundaries cannot exceed the raw maximum")
        return self


class Row(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: Text
    earned: Mark | None = None
    maximum: Mark | None = None
    topic: UUID | None = None
    category: Text | None = None
    note: Note = ""
    resolved: bool = False

    @model_validator(mode="after")
    def valid(self):
        check_pair(self.earned, self.maximum)
        return self


def check_pair(earned, maximum):
    if earned is not None and maximum is not None and earned > maximum:
        raise ValueError("Earned marks exceed available marks")


class Attempt(Record):
    day_override: bool = False
    paper: UUID
    kind: Literal["Full paper", "Topical practice"] = "Full paper"
    status: Literal["Draft", "Completed"] = "Draft"
    day: date
    mode: Literal["Quick", "Detailed", "Partial"] = "Quick"
    earned: Mark | None = None
    maximum: Mark | None = None
    rows: list[Row] = Field(default_factory=list, max_length=1000)
    duration: int | None = Field(default=None, ge=0, le=10080)
    notes: Note = ""

    @model_validator(mode="after")
    def valid(self):
        check_pair(self.earned, self.maximum)
        if self.status == "Draft":
            return self
        if self.mode != "Quick" and (
            not self.rows or any(r.earned is None or not r.maximum for r in self.rows)
        ):
            raise ValueError(
                "Each scored question needs earned marks and a positive maximum"
            )
        if self.mode != "Detailed" and (self.earned is None or not self.maximum):
            raise ValueError("Enter earned marks and a positive maximum")
        if self.mode == "Partial":
            earned, maximum = row_totals(self)
            if earned > self.earned or maximum - earned > self.maximum - self.earned:
                raise ValueError(
                    "Question totals must fit inside overall earned and lost marks"
                )
        return self


def row_totals(attempt):
    return sum(r.earned or 0 for r in attempt.rows), sum(
        r.maximum or 0 for r in attempt.rows
    )


class Attachment(Record):
    paper: UUID
    name: Text
    role: Literal["Question paper", "Mark scheme", "Completed work"]
    digest: Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]


MODELS = {
    "subjects": Subject,
    "components": Component,
    "topics": Topic,
    "exams": Exam,
    "papers": Paper,
    "thresholds": Threshold,
    "attempts": Attempt,
    "attachments": Attachment,
}
