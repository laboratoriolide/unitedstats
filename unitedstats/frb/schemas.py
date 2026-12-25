from pydantic import BaseModel, Field

from unitedstats.core.models import Provenance


class SeriesInfo(BaseModel):
    series_name: str
    title: str
    units: str
    frequency: str
    seasonally_adjusted: bool | None = Field(
        description="Null for annual series and market interest rates."
    )
    first_period: str
    last_period: str


class SearchResult(BaseModel):
    matches: list[SeriesInfo]
    note: str


class Observation(BaseModel):
    period: str = Field(
        description="'2026-11', '2026-Q3' or '2026'. A daily or weekly rate has a date; a "
        "week is dated on its last day."
    )
    value: float


class SeriesData(SeriesInfo):
    observations: list[Observation] = Field(description="Newest first.")
    citation: str


class DataResult(BaseModel):
    series: list[SeriesData]
    warnings: list[str]
    provenance: Provenance
