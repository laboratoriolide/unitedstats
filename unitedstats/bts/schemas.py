from pydantic import BaseModel, Field

from unitedstats.core.models import Provenance


class Observation(BaseModel):
    period: str = Field(description="Such as '2026-09', '2026-Q1' or '2025'.")
    value: float | None = Field(
        description="Null where BTS has no figure. It does not mean zero."
    )


class TransportSeries(BaseModel):
    series: str
    title: str
    units: str
    seasonally_adjusted: bool
    agency: str = Field(description="Who makes the figures. Name it with BTS.")
    newest_period: str = Field(
        description="The newest period BTS has, asked for or not. The figure is not "
        "for any later one."
    )
    observations: list[Observation]


class TransportResult(BaseModel):
    series: list[TransportSeries]
    citations: list[str]
    warnings: list[str]
    provenance: list[Provenance] = Field(description="One for each dataset.")
