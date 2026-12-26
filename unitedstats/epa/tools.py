from fastmcp.tools import tool

from unitedstats.epa import air
from unitedstats.epa.air import Measure, Order
from unitedstats.epa.constants import Level
from unitedstats.epa.schemas import AirQualityRanking, AirQualityResult

READ_ONLY = {"readOnlyHint": True}


@tool(annotations=READ_ONLY)
async def epa_get_air_quality(
    places: list[str], start_year: int | None = None, end_year: int | None = None
) -> AirQualityResult:
    """Get the air quality index (AQI) of counties or metro areas, by year since 1980.

    From EPA: days with good, moderate and unhealthy air, the median and the worst day,
    and which pollutant set the index. In `places`, a county has the word County
    ('Harris County, Texas'). Any other name is the metro area of a city ('Houston,
    TX') or its CBSA code. There is no figure for a state or the nation: for a state,
    use epa_rank_air_quality. Defaults to the last ten full years, or to the newest for
    more than 3 places.
    Keywords: air pollution, smog, ozone, PM2.5, particulate matter, wildfire smoke,
    unhealthy air days, clean air, dirty air.
    """
    return await air.get_air_quality(places, start_year, end_year)


@tool(annotations=READ_ONLY)
async def epa_rank_air_quality(
    level: Level = "metro",
    state: str | None = None,
    year: int | None = None,
    measure: Measure = "days_over_100",
    order: Order = "worst",
    limit: int = 10,
) -> AirQualityRanking:
    """Rank metro areas or counties by air quality in one year, in a state or the nation.

    From EPA's air quality index (AQI), since 1980. Use it for the most polluted or the
    cleanest places, and for the air of a state (`state`, with level county). `measure`
    is days_over_100 (days unhealthy at least for sensitive groups), median_aqi,
    max_aqi or percent_good. Places with too few days of data are left out. Defaults to
    the newest full year.
    Keywords: most polluted cities, worst air quality, cleanest air, smog, pollution by
    county, air quality by state.
    """
    return await air.rank_air_quality(level, state, year, measure, order, limit)
