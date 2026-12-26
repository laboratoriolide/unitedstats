from pydantic import BaseModel, Field

from unitedstats.cdc.health_measures import CountyMeasure
from unitedstats.core.models import Provenance


class StateHealthRow(BaseModel):
    year: str
    state: str
    group: str = Field(description="'Overall', or the group of adults.")
    percent: float | None = Field(description="Null if CDC published none.")
    low: float | None = Field(description="Of the 95 percent confidence interval.")
    high: float | None
    reason: str | None = Field(description="CDC's reason for a missing figure.")


class StateHealthResult(BaseModel):
    units: str
    rate_type: str = Field(description="Say which when citing a figure.")
    rows: list[StateHealthRow] = Field(
        description="Newest year first, then from high to low."
    )
    citation: str
    warnings: list[str]
    provenance: Provenance


class CountyHealthRow(BaseModel):
    fips: str = Field(description="The county's code. '59' is the nation.")
    place: str
    measure: CountyMeasure
    year: str
    percent: float | None = Field(description="Null if CDC published none.")
    low: float | None = Field(description="Of the 95 percent confidence interval.")
    high: float | None


class CountyHealthResult(BaseModel):
    units: dict[str, str]
    rate_type: str = Field(description="Say which when citing a figure.")
    rows: list[CountyHealthRow]
    total_places: int = Field(description="Places compared, before `top` cut them.")
    citation: str
    warnings: list[str]
    provenance: Provenance
