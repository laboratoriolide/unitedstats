from fastmcp.tools import tool

from unitedstats.noaa import client
from unitedstats.noaa.client import Order, RankBy
from unitedstats.noaa.constants import Level, MeasureName, Span
from unitedstats.noaa.schemas import ClimateResult, RankingResult

READ_ONLY = {"readOnlyHint": True}


@tool(annotations=READ_ONLY)
async def noaa_get_climate(
    places: list[str],
    measure: MeasureName = "average_temperature",
    span: Span = "month",
    month: int | None = None,
    start_year: int | None = None,
    end_year: int | None = None,
) -> ClimateResult:
    """Get temperature or precipitation for the US, states or counties, from 1895.

    Each value comes with its normal (the 1901-2000 average), the departure from it
    and its rank among all years, so it answers whether a month or year was the
    warmest, coldest, wettest or driest on record. `places` takes US, a state (TX or
    Texas), a county ('Harris County, Texas' or its FIPS code), DC or a climate region
    ('Southwest region'). `span` is month, winter, spring, summer, fall, year or
    year_to_date. With month, `month` 7 keeps every July; without it you get each
    month. year_to_date runs from January to `month`, or to the newest one. Winter
    2026 is December 2025 to February 2026. Without years you get the last 13 months
    or 10 years. No cities, stations, days, forecasts, snowfall or drought.
    Keywords: weather, climate change, heat, cold, rain, rainfall, hottest, history,
    anomaly, NOAA, NCEI, nClimDiv.
    """
    return await client.get_climate(places, measure, span, month, start_year, end_year)


@tool(annotations=READ_ONLY)
async def noaa_rank_places(
    level: Level = "state",
    state: str | None = None,
    measure: MeasureName = "average_temperature",
    span: Span = "month",
    month: int | None = None,
    year: int | None = None,
    rank_by: RankBy = "departure",
    order: Order = "highest",
    limit: int = 10,
) -> RankingResult:
    """Rank states or counties by temperature or precipitation, and count records.

    Use it for which states were hottest, coldest, wettest or driest, and how many had
    their warmest month or year on record. departure ranks by the difference from
    normal, value by the figure itself, and percent_of_normal is for precipitation.
    `state` keeps the counties of one state. `span` and `month` work as in
    noaa_get_climate. Without a year it takes the newest one.
    Keywords: hottest state, rainiest county, record heat, top, bottom, ranking.
    """
    return await client.rank_places(
        level, state, measure, span, month, year, rank_by, order, limit
    )
