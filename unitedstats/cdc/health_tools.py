from fastmcp.tools import tool

from unitedstats.cdc import county_health, health
from unitedstats.cdc.health_measures import (
    CountyMeasure,
    Group,
    RateType,
    StateMeasure,
)
from unitedstats.cdc.health_schemas import CountyHealthResult, StateHealthResult
from unitedstats.cdc.tools import READ_ONLY


@tool(annotations=READ_ONLY)
async def cdc_get_state_health(
    measure: StateMeasure = "obesity",
    states: list[str] | None = None,
    by: Group | None = None,
    rate_type: RateType = "Crude",
    start: str | None = None,
    end: str | None = None,
) -> StateHealthResult:
    """Get the percent of adults with a health condition or habit by state, from CDC.

    From the BRFSS telephone survey, yearly since 2011, with 95 percent confidence
    intervals. Every state in the newest year by default, from high to low, with the
    median of the states. `states` takes full names; `by` splits the adults by sex, age,
    race, education or income. High blood pressure and high cholesterol are asked in odd
    years only. Write start and end as '2025'.
    Keywords: obesity rate, obese, overweight, smoking rate, smokers, vaping, diabetes,
    hypertension, cholesterol, depression, mental health, asthma, arthritis, drinking,
    exercise, poor health, healthiest state.
    """
    return await health.get_state_health(measure, states, by, rate_type, start, end)


@tool(annotations=READ_ONLY)
async def cdc_get_county_health(
    geographies: list[str] | None = None,
    measures: list[CountyMeasure] | None = None,
    rate_type: RateType = "Crude",
    rank_by: CountyMeasure | None = None,
    top: int | None = None,
    lowest: bool = False,
) -> CountyHealthResult:
    """Get the percent of adults with a health condition or habit by county, from CDC.

    PLACES estimates from a model, one year only, with 95 percent confidence intervals.
    `geographies` takes counties, as 'Harris County, Texas', or one group: 'all
    counties' or 'all counties in Texas'. The United States by default. `rank_by` puts
    the highest first (`lowest` the lowest) and keeps `top` counties, 10 by default.
    Keywords: county health, obesity by county, smoking by county, diabetes by county,
    high blood pressure, depression, cancer, sleep, disability, national obesity rate.
    """
    return await county_health.get_county_health(
        geographies, measures, rate_type, rank_by, top, lowest
    )
