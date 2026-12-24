from pydantic import BaseModel, Field

from unitedstats.core.models import Provenance
from unitedstats.fhfa.constants import Frequency, IndexName


class Coverage(BaseModel):
    index: IndexName
    frequency: Frequency
    first_period: str
    last_period: str


class Place(BaseModel):
    place_id: str
    name: str
    level: str
    available: list[Coverage]


class PlacesResult(BaseModel):
    matches: list[Place]
    total_matches: int
    provenance: Provenance


class PricePoint(BaseModel):
    period: str = Field(description="'2026-09' for a month, '2026-Q3' for a quarter.")
    value: float = Field(description="Level of the index.")
    change_previous: float | None = Field(
        description="Percent change from the month or quarter before."
    )
    change_year: float | None = Field(
        description="Percent change from the same period a year earlier."
    )
    standard_error: float | None = Field(
        description="Of the index level. All-transactions only."
    )
    note: str | None = Field(description="FHFA's warning about this period.")


class PlacePrices(BaseModel):
    place_id: str
    name: str
    level: str
    units: str
    seasonally_adjusted: bool
    observations: list[PricePoint] = Field(description="Newest first.")
    citation: str


class PricesResult(BaseModel):
    index: IndexName
    index_description: str
    frequency: Frequency
    places: list[PlacePrices]
    note: str
    warnings: list[str]
    provenance: Provenance


class RankedPlace(BaseModel):
    rank: int = Field(description="1 is the largest increase.")
    place_id: str
    name: str
    change_quarter: float | None = Field(
        description="Percent, from the quarter before."
    )
    change_year: float | None = Field(description="Percent, over four quarters.")
    change_five_years: float | None = Field(description="Percent, over 20 quarters.")
    note: str | None = Field(description="FHFA's warning about this quarter.")


class RankingResult(BaseModel):
    index: IndexName
    period: str
    seasonally_adjusted: bool
    ranked_by: str
    places_ranked: int
    rows: list[RankedPlace]
    united_states: RankedPlace | None = Field(
        description="The national figures, for comparison. Its rank is 0."
    )
    note: str
    citation: str
    provenance: Provenance
