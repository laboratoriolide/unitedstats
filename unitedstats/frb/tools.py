from fastmcp.tools import tool

from unitedstats.frb import client
from unitedstats.frb.schemas import DataResult, SearchResult

READ_ONLY = {"readOnlyHint": True}


@tool(annotations=READ_ONLY)
async def frb_search_series(query: str = "") -> SearchResult:
    """Find a Federal Reserve Board series on industry or consumer credit.

    Searches every series of two releases. G.17: industrial production, capacity and
    capacity utilization by industry and market group, and motor vehicle assemblies.
    G.19: consumer credit by type and lender, and interest rates on credit cards, car
    loans and personal loans. An empty query lists the headline series.
    Keywords: factory output, manufacturing, mining, utilities, household debt,
    student loans, auto loans, revolving credit.
    """
    return await client.search(query)


@tool(annotations=READ_ONLY)
async def frb_get_series(
    series_names: list[str],
    start_year: int | None = None,
    end_year: int | None = None,
) -> DataResult:
    """Get industrial production, capacity utilization or consumer credit figures.

    Returns observations from the Federal Reserve Board, newest first, with a citation
    for each series. Defaults to the last three calendar years. Names come from
    frb_search_series, such as IP.B50001.S (industrial production), CAPUTL.B50001.S
    (capacity utilization) and DTCTL.M (total consumer credit).
    Keywords: factory output, manufacturing output, car production, credit card debt,
    credit card interest rate, student loan debt, auto loans, latest, history.
    """
    return await client.get_series(series_names, start_year, end_year)
