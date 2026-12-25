from pydantic import BaseModel, Field

from unitedstats.core.models import Provenance
from unitedstats.noaa.constants import MeasureName, Span


class Reading(BaseModel):
    value: float
    normal: float = Field(description="Average of the same months in the base years.")
    departure: float = Field(description="Value minus normal.")
    percent_of_normal: float | None = Field(description="Precipitation only.")
    rank_highest: int = Field(
        description="1 is the warmest (or wettest) of years_ranked, newest included."
    )
    rank_lowest: int = Field(description="1 is the coldest (or driest).")
    tied: bool = Field(description="Whether another year has the same value.")
    years_ranked: int


class Observation(Reading):
    period: str = Field(
        description="'2026-11' for a month. '2026' for a season, a year to date or a "
        "year: `covers` says which months."
    )


class PlaceClimate(BaseModel):
    place_id: str = Field(description="US, a state's letters, a region or a FIPS code.")
    name: str
    base_years: str = Field(description="The years that `normal` averages.")
    observations: list[Observation] = Field(description="Newest first.")


class ClimateResult(BaseModel):
    measure: MeasureName
    description: str
    units: str
    span: Span
    covers: str
    places: list[PlaceClimate]
    note: str
    warnings: list[str]
    citation: str
    provenance: list[Provenance]


class RankedPlace(Reading):
    rank: int = Field(description="In the order asked for. Equal places share it.")
    place_id: str
    name: str


class RankingResult(BaseModel):
    measure: MeasureName
    description: str
    units: str
    period: str
    covers: str
    ranked_by: str
    order: str
    places_ranked: int
    places_at_record_high: int = Field(
        description="Places whose value is the highest of all their years, or ties it."
    )
    places_at_record_low: int
    rows: list[RankedPlace]
    united_states: Reading | None = Field(
        description="The contiguous states, for comparison."
    )
    note: str
    citation: str
    provenance: list[Provenance]
