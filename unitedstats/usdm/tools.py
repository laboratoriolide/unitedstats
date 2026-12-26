import datetime
from typing import Literal

from fastmcp.tools import tool

from unitedstats.usdm import client
from unitedstats.usdm.client import Frequency, Order
from unitedstats.usdm.constants import Counting, Level, Measure
from unitedstats.usdm.schemas import DroughtRanking, DroughtResult

READ_ONLY = {"readOnlyHint": True}


@tool(annotations=READ_ONLY)
async def usdm_get_drought(
    places: list[str] | None = None,
    start_date: datetime.date | None = None,
    end_date: datetime.date | None = None,
    frequency: Frequency = "week",
    measure: Measure = "area_percent",
    counting: Counting = "or_worse",
) -> DroughtResult:
    """Get how much of the US, a state or a county is in drought, week by week.

    From the U.S. Drought Monitor, whose weekly map starts in January 2000. `places`
    takes US (50 states, D.C. and Puerto Rico), 'lower 48', a state or a county ('Harris
    County, Texas' or its FIPS code); without it you get both national figures. Levels
    go from D0 (abnormally dry, not drought) to D4 (exceptional). `counting` or_worse
    gives D1 to D4 together, as the news does; only gives each level alone. Without
    dates you get the last month; the same day in both gives the map in force then.
    `frequency` year gives the worst week of each year, for records and long histories.
    `measure` people counts who lives there. Not a forecast; for rain use NOAA's tools.
    Keywords: drought levels, drought map, dry conditions, extreme drought, USDM, D4.
    """
    return await client.get_drought(
        places, start_date, end_date, frequency, measure, counting
    )


@tool(annotations=READ_ONLY)
async def usdm_rank_places(
    level: Literal["state", "county"] = "state",
    state: str | None = None,
    at_least: Level = "D1",
    date: datetime.date | None = None,
    order: Order = "highest",
    limit: int = 10,
) -> DroughtRanking:
    """Rank states or counties by the share of their area in drought, in one week.

    Use it for which states have the worst drought, and how many have any. `at_least`
    D1 counts all drought, D3 extreme and exceptional only. `state` keeps the counties
    of one state. `date` takes the map in force that day; without it, the newest. From
    the U.S. Drought Monitor.
    Keywords: worst drought, driest places, states in drought, counties in drought, top.
    """
    return await client.rank_places(level, state, at_least, date, order, limit)
