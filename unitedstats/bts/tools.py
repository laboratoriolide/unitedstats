from fastmcp.tools import tool

from unitedstats.bts import transport
from unitedstats.bts.constants import Name
from unitedstats.bts.schemas import TransportResult

READ_ONLY = {"readOnlyHint": True}


@tool(annotations=READ_ONLY)
async def bts_get_transport(
    series: list[Name],
    start: str | None = None,
    end: str | None = None,
    seasonally_adjusted: bool = False,
    yearly: bool = False,
) -> TransportResult:
    """Get US transport figures: traffic deaths, air passengers, miles driven, transit.

    National figures by month, from the Bureau of Transportation Statistics. Also flights
    on time, gasoline and diesel prices, and output indexes of freight and passenger
    transportation. Traffic deaths and their rate per mile are by quarter, since 2008.
    Write start and end as '2026-08', '2026-Q1' or '2025'; without them you get the last
    13 months or 9 quarters. `yearly` adds up the passengers, miles, trips or deaths of
    each whole year. `seasonally_adjusted` is for air passengers and miles, to compare a
    month with the one before.
    Keywords: car crashes, road deaths, highway fatalities, airline traffic, people
    flying, flight delays, vehicle miles traveled, VMT, driving, subway and bus
    ridership, public transportation, gas prices, fuel, trucking, transportation
    services index.
    """
    return await transport.get_transport(
        series, start, end, seasonally_adjusted, yearly
    )
