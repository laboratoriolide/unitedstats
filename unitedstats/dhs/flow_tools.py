from fastmcp.tools import tool

from unitedstats.dhs import flows
from unitedstats.dhs.encounters import Frequency
from unitedstats.dhs.flow_schemas import FlowResult
from unitedstats.dhs.flows import Protection
from unitedstats.dhs.tools import READ_ONLY


@tool(annotations=READ_ONLY)
async def dhs_get_refugees_and_asylum(
    kind: Protection,
    nationalities: list[str] | None = None,
    start_year: int | None = None,
    end_year: int | None = None,
) -> FlowResult:
    """Get refugee arrivals or people granted asylum, by nationality and fiscal year.

    refugees counts people who arrived as refugees; asylum counts people granted
    asylum, affirmatively (by USCIS) and defensively (by an immigration judge), not
    those who applied. `nationalities` takes countries (Venezuela), regions (Africa) or
    Total. Without it you get the total and the 10 countries with the most. The last 5
    fiscal years unless you give `start_year`: totals start in 1980 for refugees and
    1990 for asylum, and nationalities in 2015. Ends in fiscal 2024.
    Keywords: refugee admissions, resettlement, asylees, asylum seekers granted,
    protection, persecution, Afghanistan, Cuba, DHS yearbook.
    """
    return await flows.get_protection(kind, nationalities, start_year, end_year)


@tool(annotations=READ_ONLY)
async def dhs_get_removals_and_returns(
    nationalities: list[str] | None = None,
    frequency: Frequency = "fiscal_year",
    start_year: int | None = None,
    end_year: int | None = None,
) -> FlowResult:
    """Get deportations: DHS removals, returns and expulsions, by nationality.

    Keeps apart removals (with an order of removal), enforcement returns (without one),
    administrative returns (mostly ship crew) and Title 42 expulsions. `nationalities`
    takes countries (Mexico), regions (South America) or Total. Without it you get the
    total and the 10 countries with the most removals. `start_year` and `end_year` are
    fiscal years, also with frequency "month"; the last 5 by default, or 2 by month.
    Totals start in 1892, nationalities in 2014 and months in October 2009. Years after
    2023 and all months are preliminary, have no regions, and end in November 2024.
    Keywords: deported, deportation, ICE removals, repatriations, voluntary departure,
    immigration enforcement, sent back, expelled, Mexico, Guatemala, Ecuador.
    """
    return await flows.get_removals(nationalities, frequency, start_year, end_year)
