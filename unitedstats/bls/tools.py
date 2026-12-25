from fastmcp.tools import tool

from unitedstats.bls import client, search
from unitedstats.bls.schemas import DataResult, SearchResult, SeriesInfo

READ_ONLY = {"readOnlyHint": True}
MAX_QUERY_CHARS = 500
# Every state and the District of Columbia, plus the national series beside them.
MAX_MATCHES = 60


@tool(annotations=READ_ONLY)
def bls_search_series(query: str = "") -> SearchResult:
    """Find the BLS series ID for a US labour or price indicator.

    Covers the national headline series (CPI, core CPI, PPI, unemployment, payrolls,
    earnings, hours, employment costs, productivity); job openings, hires, quits and
    layoffs by industry and by state; unemployment and labor force of each state;
    wages and employment of about 830 occupations, for the country or a state; and
    unemployment, jobs, wages and establishments of each county, the jobs in total or by
    industry group. Name
    the measure, the place and the occupation or industry: "median wage registered nurses
    Texas", "quits rate retail", "unemployment rate by state", "manufacturing jobs Harris
    County, Texas". An empty query lists the
    headline series. It does not call BLS, so it costs none of the daily allowance.
    Keywords: inflation, jobs, wages, salary, labor market, jobless rate, cost of
    living, occupation, vacancies, turnover, state, county.
    """
    found = search.find(query[:MAX_QUERY_CHARS])
    notes = list(found.notes)
    if len(found.series) > MAX_MATCHES:
        notes.append(
            f"{len(found.series)} series fit; the first {MAX_MATCHES} are here. Name "
            "fewer places, occupations or measures to see the rest."
        )
    notes.append(
        "For metropolitan areas or other detail, pass any BLS series ID to "
        "bls_get_series. A call takes up to 25 IDs without a key."
    )
    return SearchResult(
        matches=[
            SeriesInfo(**{f: getattr(s, f) for f in SeriesInfo.model_fields})
            for s in found.series[:MAX_MATCHES]
        ],
        notes=notes,
    )


@tool(annotations=READ_ONLY)
async def bls_get_series(
    series_ids: list[str],
    start_year: int | None = None,
    end_year: int | None = None,
) -> DataResult:
    """Get observations for BLS series, newest first, with a citation for each.

    Defaults to the last three calendar years. Ask for several series in one
    call: each call counts against a daily allowance.
    Keywords: time series, history, trend, monthly data, inflation, unemployment,
    jobs, wages, job openings, layoffs, state unemployment, wages by occupation, county jobs, wages
    and unemployment.
    """
    return await client.get_series(series_ids, start_year, end_year)


@tool(annotations=READ_ONLY)
async def bls_get_latest(series_ids: list[str]) -> DataResult:
    """Get the most recent observation of each BLS series, with a citation.

    Keywords: latest, current, newest figure, inflation, unemployment, jobs, wages.
    """
    return await client.get_latest(series_ids)
