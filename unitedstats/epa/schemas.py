from pydantic import BaseModel, Field

from unitedstats.core.models import Provenance
from unitedstats.epa.constants import Level


class AirQualityRow(BaseModel):
    place: str
    level: Level
    cbsa_code: str | None = Field(description="Of a metro area.")
    year: int
    days_with_aqi: int = Field(
        description="Days with any reading. The days below are out of these, not of 365."
    )
    good_days: int = Field(description="Index of 0 to 50.")
    moderate_days: int = Field(description="51 to 100.")
    unhealthy_for_sensitive_days: int = Field(description="101 to 150.")
    unhealthy_days: int = Field(description="151 to 200, unhealthy for everyone.")
    very_unhealthy_days: int = Field(description="201 to 300.")
    hazardous_days: int = Field(description="301 or more.")
    days_over_100: int = Field(description="The last four categories together.")
    percent_good: float = Field(description="Good days out of the days with an index.")
    median_aqi: int
    percentile_90_aqi: int
    max_aqi: int = Field(description="The worst day of the year.")
    main_pollutant_days: dict[str, int] = Field(
        description="Days on which each pollutant set the index. One left out set none, "
        "or was not measured."
    )


class AirQualityResult(BaseModel):
    rows: list[AirQualityRow] = Field(description="By place, newest year first.")
    data_as_of: str = Field(description="Date of EPA's file for the newest year here.")
    citation: str
    warnings: list[str]
    provenance: Provenance


class RankedRow(AirQualityRow):
    rank: int = Field(description="Places with the same value share it.")


class AirQualityRanking(BaseModel):
    rows: list[RankedRow]
    places_ranked: int
    places_left_out: int = Field(description="With too few days of data to compare.")
    data_as_of: str
    citation: str
    warnings: list[str]
    provenance: Provenance
