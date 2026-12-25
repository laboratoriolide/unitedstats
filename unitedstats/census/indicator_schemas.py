from pydantic import BaseModel, Field

from unitedstats.core.models import Provenance


class IndicatorInfo(BaseModel):
    indicator: str = Field(description="Pass this to census_get_indicators.")
    title: str
    program: str = Field(description="The Census program, to name in the citation.")
    units: str = Field(
        description="'annual rate' means the month's pace kept up for a year, not the "
        "month's own count."
    )
    frequency: str
    seasonally_adjusted: bool
    first_period: str
    last_period: str


class IndicatorSearchResult(BaseModel):
    matches: list[IndicatorInfo]
    note: str
    provenance: Provenance


class IndicatorObservation(BaseModel):
    period: str = Field(description="'2026-11' or '2026-Q3'.")
    value: float
    sampling_error: float | None = Field(
        description="What the series' sampling_error_is says. Null if Census's file has none, not because the value is exact."
    )


class IndicatorSeries(IndicatorInfo):
    sampling_error_is: str | None = Field(
        description="A coefficient of variation or relative standard error is a "
        "percent of the value; a standard error or confidence interval is in its unit."
    )
    observations: list[IndicatorObservation] = Field(description="Newest first.")
    citation: str


class IndicatorResult(BaseModel):
    series: list[IndicatorSeries]
    warnings: list[str]
    provenance: Provenance
