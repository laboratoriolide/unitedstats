from fastmcp.tools import tool

from unitedstats.ncua import units
from unitedstats.ncua.constants import Frequency
from unitedstats.ncua.schemas import SearchResult, TotalsResult

READ_ONLY = {"readOnlyHint": True}


@tool(annotations=READ_ONLY)
async def ncua_get_credit_union_totals(
    places: list[str] | None = None,
    frequency: Frequency = "quarter",
    start: str | None = None,
    end: str | None = None,
) -> TotalsResult:
    """Get how many credit unions there are, and their members, assets and net income.

    Totals of the federally insured credit unions from NCUA, with their shares
    (deposits) and loans, for the nation and states since 2008. `places` takes names or
    postal codes; "all states" lists them all. `frequency` is quarter, with start and
    end like '2026-Q3', or year for the fourth quarters, with start and end like '2025'.
    At most 20 quarters per call. Without dates you get the last 5, or only the newest
    for more than 3 places. For banks use fdic_get_industry.
    Keywords: number of credit unions, credit union members, credit union deposits,
    credit union loans, credit union profits, credit union industry, NCUA.
    """
    return await units.get_totals(places, frequency, start, end)


@tool(annotations=READ_ONLY)
async def ncua_search_credit_unions(
    name: str | None = None,
    state: str | None = None,
    quarter: str | None = None,
    limit: int = 10,
) -> SearchResult:
    """Find a credit union by name, or list the largest of the country or a state.

    Each has its charter number, city, members, assets, shares (deposits), loans and
    net income. Leave out `name` for the largest ones; it also takes a charter number.
    `quarter` is the newest by default, and can be '2020-Q4' for an older report.
    For banks use fdic_search_banks.
    Keywords: biggest credit unions, top credit unions by assets, Navy Federal, PenFed,
    credit union charter number, balance sheet of a credit union, call report.
    """
    return await units.search(name, state, quarter, limit)
