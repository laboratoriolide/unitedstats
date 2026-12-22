import re

from fastmcp.tools import tool

from unitedstats.bls import client
from unitedstats.bls.schemas import DataResult, SearchResult, SeriesInfo
from unitedstats.bls.series import SERIES

READ_ONLY = {"readOnlyHint": True}


@tool(annotations=READ_ONLY)
def bls_search_series(query: str = "") -> SearchResult:
    """Find the BLS series ID for a US labour or price indicator.

    Searches a short curated list of national headline series (CPI, core CPI,
    PPI, unemployment, payrolls, earnings, hours, job openings, quits,
    employment costs, productivity). An empty query lists them all.
    Keywords: inflation, jobs, wages, labor market, jobless rate, cost of living.
    """
    words = re.findall(r"[a-z0-9]+", query.lower())
    scored = []
    for s in SERIES:
        text = set(
            re.findall(r"[a-z0-9]+", f"{s.series_id} {s.title} {s.keywords}".lower())
        )
        score = sum(word in text for word in words)
        if score or not words:
            scored.append((score, s))
    scored.sort(key=lambda pair: -pair[0])
    return SearchResult(
        matches=[
            SeriesInfo(**{f: getattr(s, f) for f in SeriesInfo.model_fields})
            for _, s in scored
        ],
        note=(
            "Curated headline series only. For states, industries or other detail, "
            "pass any BLS series ID to bls_get_series."
        ),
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
    jobs, wages.
    """
    return await client.get_series(series_ids, start_year, end_year)


@tool(annotations=READ_ONLY)
async def bls_get_latest(series_ids: list[str]) -> DataResult:
    """Get the most recent observation of each BLS series, with a citation.

    Keywords: latest, current, newest figure, inflation, unemployment, jobs, wages.
    """
    return await client.get_latest(series_ids)
