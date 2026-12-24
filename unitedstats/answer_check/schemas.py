import re
from collections.abc import Awaitable, Callable
from typing import Literal, NamedTuple

from pydantic import BaseModel, Field, field_validator

from unitedstats.core.models import Provenance

NUMBER = re.compile(r"[+-]?(\d+|\d{1,3}(,\d{3})+)?(\.\d+)?")
PERIOD = r"^\d{4}(-(0[1-9]|1[0-2]|Q[1-4]|H[12]))?$"

Measure = Literal[
    "level",
    "change",
    "percent_change",
    "change_12_months",
    "percent_change_12_months",
]
Check = Literal[
    "value",
    "scale",
    "unit",
    "seasonal_adjustment",
    "geography",
    "newer_period",
    "not_published",
    "series",
]


def clean_number(text: str) -> str:
    """'$1,234.50' -> '1234.50'. A typeset minus and (1.2) both mean negative."""
    text = re.sub(r"[\s$%]", "", text).replace("\N{MINUS SIGN}", "-")
    if text.startswith("(") and text.endswith(")"):
        text = "-" + text[1:-1]
    if not NUMBER.fullmatch(text) or not re.search(r"\d", text):
        raise ValueError("Pass the number as the answer writes it, such as '4.0'.")
    return text.replace(",", "")


class CitedFigure(BaseModel):
    """One figure the answer reports, and the series it comes from."""

    value: str | int | float | None = Field(
        description="The number as the answer writes it, as text to keep its zeros: "
        "'4.0', '159.5', '-0.1' for a fall of 0.1. It is matched at the precision "
        "written. Null if the answer says the figure is not published."
    )
    period: str = Field(
        pattern=PERIOD,
        description="Reference period: '2026-11', '2026-Q3', '2026-H1' or '2026'.",
    )
    series_id: str | None = Field(
        default=None, description="The agency's series ID, such as LNS14000000."
    )
    source: str = Field(default="bls", description="Agency: 'bls'.")
    unit: str | None = Field(
        default=None,
        description="As written: 'percent', 'jobs', 'million jobs', 'dollars'. A "
        "scale word (thousand, million, billion, trillion) multiplies the value.",
    )
    measure: Measure | None = Field(
        default=None,
        description="What the figure says about the series: its level, or its change "
        "from the period before or from 12 months before, in units or in percent. "
        "Inflation is percent_change_12_months; jobs added in a month is change.",
    )
    seasonally_adjusted: bool | None = Field(
        default=None, description="What the answer says; null if it does not say."
    )
    geography: str | None = Field(
        default=None, description="The place the figure is for, such as 'Texas'."
    )

    @field_validator("value")
    @classmethod
    def _readable(cls, value: str | float | None) -> str | float | None:
        if value is not None:
            clean_number(str(value))
        return value


class Problem(BaseModel):
    figure: int = Field(description="Position in `figures`, from 0.")
    check: Check
    problem: str
    fix: str


class Note(BaseModel):
    figure: int = Field(description="Position in `figures`, from 0.")
    note: str


class AnswerCheck(BaseModel):
    problems: list[Problem] = Field(description="What to correct before answering.")
    confirmed: list[int] = Field(
        description="Positions of the figures that agree with the source."
    )
    not_checked: list[Note] = Field(
        description="Figures this server could not re-read. They are not confirmed."
    )
    notes: list[Note] = Field(description="What the answer should also say.")
    provenance: list[Provenance]


class ReadObservation(NamedTuple):
    value: float | None
    preliminary: bool = False
    footnotes: tuple[str, ...] = ()


class ReadSeries(NamedTuple):
    """A series as an agency's reader hands it over. None means not known."""

    observations: dict[str, ReadObservation]  # by period, written as in CitedFigure
    units: str | None = None
    seasonally_adjusted: bool | None = None
    adjusted_twin: str | None = None  # the adjusted version of an unadjusted series
    national: bool | None = None


class Reading(NamedTuple):
    series: dict[str, ReadSeries]  # by the ID asked for; without the ones not found
    provenance: list[Provenance]


# (series IDs, years needed) -> what the agency publishes now.
Reader = Callable[[list[str], set[int]], Awaitable[Reading]]
