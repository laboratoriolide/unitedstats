from typing import Literal

from pydantic import BaseModel, Field

from unitedstats.core.models import Provenance

Verdict = Literal["higher", "lower", "not significantly different"]


class Score(BaseModel):
    place: str
    year: int
    value: float | None = Field(description="Null if NCES does not publish it.")
    published_as: int | None = Field(
        description="The whole number NCES prints, rounded from more decimals than "
        "`value` has. Report this one."
    )
    standard_error: float | None = Field(
        description="A 95 percent interval is about two of these on each side."
    )
    accommodations: bool = Field(
        description="False for a test that gave no accommodations, such as more time, "
        "to students with disabilities or learning English. Some years have both."
    )
    note: str | None = None


class Change(BaseModel):
    place: str
    from_year: int
    to_year: int
    change: float = Field(
        description="From unrounded figures. Points of the scale or percentage points."
    )
    verdict: Verdict = Field(
        description="NCES's own test at the 5 percent level: the last year against the "
        "first. Do not say it rose or fell if it is not significantly different."
    )
    p_value: float


class ScoresResult(BaseModel):
    subject: str
    grade: int
    measure: str
    units: str
    rows: list[Score] = Field(description="Place by place, newest first.")
    changes: list[Change] = Field(description="One for each place that has both years.")
    no_data: list[str] = Field(
        description="Years without results: the place did not take part, or no state did."
    )
    citation: str
    warnings: list[str]
    provenance: Provenance


class StateRow(BaseModel):
    place: str
    value: float
    published_as: int = Field(description="The whole number NCES prints.")
    standard_error: float | None
    difference: float | None = Field(
        description="From `compared_with`, before rounding. Null for that place itself."
    )
    verdict: Verdict | None = Field(
        description="NCES's own test of that difference at the 5 percent level."
    )
    change: float | None = Field(
        default=None, description="Since `change_since`, before rounding."
    )
    change_verdict: Verdict | None = Field(
        default=None, description="This year against `change_since`, by NCES's test."
    )


class StatesResult(BaseModel):
    subject: str
    grade: int
    measure: str
    units: str
    year: int
    compared_with: str
    change_since: int | None
    rows: list[StateRow] = Field(
        description="Highest value first. The order is not a ranking: many neighbors "
        "do not differ significantly."
    )
    higher: int = Field(description="Places significantly above `compared_with`.")
    lower: int
    not_different: int
    no_data: list[str] = Field(description="Places without a published result.")
    citation: str
    warnings: list[str]
    provenance: Provenance
