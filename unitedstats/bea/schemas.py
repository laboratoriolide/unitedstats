from typing import Literal

from pydantic import BaseModel, Field

from unitedstats.core.models import Provenance


class LineInfo(BaseModel):
    line: int
    label: str
    units: str | None = Field(
        default=None, description="Null for state tables; the data carry it."
    )


class TableInfo(BaseModel):
    table: str
    title: str
    covers: Literal["nation", "states"]


class TableSearch(BaseModel):
    matches: list[TableInfo] = Field(description="Best match first.")
    note: str


class TableLines(BaseModel):
    table: str
    title: str
    lines: list[LineInfo] = Field(
        description="In table order. A line such as 'Goods' belongs to the heading "
        "above it."
    )
    provenance: Provenance


class Observation(BaseModel):
    period: str = Field(description="'2026-11', '2026-Q3' or '2026'.")
    value: float | None = Field(description="Null when BEA publishes no number.")


class StateObservation(Observation):
    percent_change: float | None = Field(
        description="Change from the period before, computed by UnitedStats from BEA's "
        "values. Not an annual rate. Null unless requested."
    )
    note: str | None = Field(description="Why BEA gives no number.")


class NationalSeries(BaseModel):
    line: int
    label: str
    units: str
    series_code: str
    observations: list[Observation] = Field(description="Newest first.")


class NationalResult(BaseModel):
    table: str
    title: str
    last_revised: str | None = Field(
        description="BEA's date for the table. It tells which estimate this is."
    )
    notes: list[str] = Field(description="BEA's notes, with units and adjustment.")
    series: list[NationalSeries]
    citation: str
    warnings: list[str]
    provenance: Provenance


class Area(BaseModel):
    area: str
    observations: list[StateObservation] = Field(description="Newest first.")


class StateResult(BaseModel):
    table: str
    title: str
    line: int
    label: str
    units: str
    last_updated: str | None = Field(description="BEA's own note.")
    notes: list[str] = Field(description="BEA's notes to the table.")
    areas: list[Area] = Field(
        description="In the order asked for. When all were asked for: the United States, "
        "then the states and the District of Columbia from highest to lowest in the "
        "newest period."
    )
    citation: str
    warnings: list[str]
    provenance: Provenance
