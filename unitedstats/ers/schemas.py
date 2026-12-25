from pydantic import BaseModel, Field

from unitedstats.core.models import Provenance


class Forecast(BaseModel):
    """ERS's forecast of the change in the yearly average price."""

    year: int
    midpoint: float = Field(description="Percent.")
    lower_bound: float = Field(description="Of the 95 percent prediction interval.")
    upper_bound: float


class AnnualChange(BaseModel):
    year: int
    percent_change: float


class LatestChanges(BaseModel):
    month: str = Field(description="The newest month, such as '2026-11'.")
    from_previous_month: float | None = Field(
        description="Percent, not seasonally adjusted."
    )
    from_year_earlier: float | None = Field(description="Percent.")
    year_to_date: float | None = Field(
        description="ERS's change of the average of this year so far from last "
        "year's average, in percent."
    )


class FoodPrice(BaseModel):
    item: str
    part_of: str | None = Field(description="The group that holds it.")
    percent_of_food_spending: float | None
    latest: LatestChanges
    forecasts: list[Forecast]
    annual: list[AnnualChange] = Field(
        description="Published changes in the yearly average, newest first."
    )
    average_20_years: float | None = Field(
        description="Average yearly change over 20 years, in percent."
    )


class FoodPricesResult(BaseModel):
    items: list[FoodPrice]
    released: str | None = Field(description="When ERS last updated the forecasts.")
    next_release: str | None
    citation: str
    warnings: list[str]
    provenance: Provenance


class PastForecast(BaseModel):
    made: str = Field(description="Month ERS made it, such as '2025-07'.")
    midpoint: float = Field(description="Percent.")
    lower_bound: float
    upper_bound: float


class PastForecastsResult(BaseModel):
    item: str
    year: int = Field(description="The year forecast.")
    actual: float | None = Field(
        description="The published percent change. Null until the year is over."
    )
    forecasts: list[PastForecast] = Field(description="Newest first.")
    citation: str
    warnings: list[str]
    provenance: Provenance


class FarmSeriesInfo(BaseModel):
    series_id: str
    title: str
    units: str
    years: str = Field(description="Years with national figures, forecasts included.")
    state_years: str | None = Field(description="Null if there are no state figures.")


class FarmSearchResult(BaseModel):
    matches: list[FarmSeriesInfo]
    note: str


class FarmObservation(BaseModel):
    year: int
    value: float
    forecast: bool = Field(description="True if ERS forecast it, not estimated it.")


class FarmSeries(BaseModel):
    series_id: str
    title: str
    place: str
    units: str
    observations: list[FarmObservation] = Field(description="Newest first.")


class FarmResult(BaseModel):
    series: list[FarmSeries]
    released: str
    citation: str
    warnings: list[str]
    provenance: Provenance


class FoodSecurity(BaseModel):
    place: str
    group: str
    period: str = Field(description="A year, or three years averaged: '2022-2024'.")
    food_insecure_percent: float
    food_insecure_margin_of_error: float | None = Field(
        description="At the 90 percent level. ERS gives it for the state table only."
    )
    very_low_food_security_percent: float | None
    very_low_margin_of_error: float | None
    total_thousands: float | None = Field(description="Size of the group.")
    food_insecure_thousands: float | None


class FoodSecurityResult(BaseModel):
    rows: list[FoodSecurity]
    citation: str
    warnings: list[str]
    provenance: Provenance
