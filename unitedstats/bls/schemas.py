from pydantic import BaseModel, Field

from unitedstats.core.models import Provenance


class SeriesInfo(BaseModel):
    series_id: str
    title: str
    units: str
    frequency: str
    seasonally_adjusted: bool


class SearchResult(BaseModel):
    matches: list[SeriesInfo]
    note: str


class Observation(BaseModel):
    period: str = Field(description="'2026-11', '2026-Q3', '2026-H1' or '2026'.")
    value: float | None = Field(description="Null when BLS publishes no value.")
    preliminary: bool
    footnotes: list[str]


class SeriesData(BaseModel):
    series_id: str
    title: str | None = Field(description="Null outside the curated list.")
    units: str | None
    seasonally_adjusted: bool | None
    observations: list[Observation] = Field(description="Newest first.")
    citation: str


class DataResult(BaseModel):
    series: list[SeriesData]
    warnings: list[str]
    provenance: Provenance
