from fastmcp.tools import tool

from unitedstats.bjs import victims
from unitedstats.bjs.constants import Characteristic, Crime, Measure
from unitedstats.bjs.schemas import GroupResult, TrendResult, VictimizationResult

READ_ONLY = {"readOnlyHint": True}


@tool(annotations=READ_ONLY)
async def bjs_get_victimization(
    crimes: list[Crime] | None = None,
    measure: Measure = "rate",
    report_year: int | None = None,
) -> VictimizationResult:
    """Get how common each kind of crime is in the United States, with margins of error.

    National figures from the Bureau of Justice Statistics' survey of victims (NCVS):
    violent crime, rape, robbery, assault, domestic violence, burglary, car theft, other
    theft and vandalism. `measure` is rate (per 1,000 persons or households), number of
    victimizations, or percent_reported (share reported to police). Without `crimes` you
    get every kind. `report_year` picks an older report, 2021 to 2024, each with the
    five years up to it. No homicide, states or cities.
    Keywords: crime rate, victims, stolen car, break-in, mugging, most common crimes,
    sexual assault, unreported crime, is crime going up.
    """
    return await victims.get_victimization(crimes, measure, report_year)


@tool(annotations=READ_ONLY)
async def bjs_get_violent_crime_trend(
    start_year: int | None = None, end_year: int | None = None
) -> TrendResult:
    """Get the rate of violent crime in the United States each year from 1993 to 2024.

    Violent victimizations per 1,000 persons age 12 or older, all of them and the ones
    reported to police, with margins of error and BJS's test against 2024. No homicide.
    For 2025, kinds of crime or property crime use bjs_get_victimization.
    Keywords: crime trend, history of violence, crime since the 1990s, long-term, safer.
    """
    return await victims.get_trend(start_year, end_year)


@tool(annotations=READ_ONLY)
async def bjs_get_victimization_by_group(
    by: Characteristic, report_year: int | None = None
) -> GroupResult:
    """Get who the victims of violent crime are: rates by sex, race, age, income or area.

    National rates for two years, from the Bureau of Justice Statistics' survey. `by` is
    sex, race_or_hispanic_origin, age, marital_status, household_income or residence
    (urban, suburban, rural). Residence also has property crime. `report_year` is 2021
    to 2024, and the newest without it. No homicide, states or cities.
    Keywords: victims of crime, women, men, Black, Hispanic, young people, elderly, poor,
    big cities, rural crime.
    """
    return await victims.get_by_group(by, report_year)
