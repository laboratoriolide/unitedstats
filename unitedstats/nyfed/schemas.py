from typing import Literal

from pydantic import BaseModel, Field

from unitedstats.core.models import Provenance


class Percentiles(BaseModel):
    """Volume-weighted percentiles of the day's transactions, in percent."""

    p1: float
    p25: float
    p75: float
    p99: float


class DailyRate(BaseModel):
    date: str = Field(
        description="The day of the transactions, published the next business day. For "
        "the SOFR averages and index, the day they were published."
    )
    value: float
    target_low: float | None = Field(
        description="EFFR only: bottom of the FOMC target range that day, or the single "
        "target before December 16, 2008."
    )
    target_high: float | None = Field(
        description="EFFR only: top of the range. Null when there was a single target."
    )
    volume_billions: float | None = Field(description="Dollars traded, in billions.")
    percentiles: Percentiles | None
    revised: bool
    footnote: int | None = Field(
        description="Number of the footnote on the New York Fed's page for the rate."
    )


class RateData(BaseModel):
    rate: str
    title: str
    units: str
    observations: list[DailyRate] = Field(description="Newest first.")
    citation: str


class RatesResult(BaseModel):
    rates: list[RateData]
    warnings: list[str]
    provenance: Provenance


class TargetChange(BaseModel):
    date: str = Field(
        description="First day with the new target in the data, usually the day after "
        "the FOMC announced it."
    )
    direction: Literal["raised", "lowered"]
    low: float = Field(description="Bottom of the range, or the single target.")
    high: float | None = Field(description="Null when there was a single target.")
    previous_low: float
    previous_high: float | None


class TargetChangesResult(BaseModel):
    changes: list[TargetChange] = Field(description="Newest first.")
    current_low: float = Field(description="Target on the last day covered.")
    current_high: float | None
    covers_from: str
    covers_to: str
    note: str
    citation: str
    provenance: Provenance
