from typing import Literal

from fastmcp.tools import tool

from unitedstats.fhfa import client
from unitedstats.fhfa.client import RankBy
from unitedstats.fhfa.constants import Frequency, IndexName, Level
from unitedstats.fhfa.schemas import PlacesResult, PricesResult, RankingResult

READ_ONLY = {"readOnlyHint": True}


@tool(annotations=READ_ONLY)
async def fhfa_search_places(query: str) -> PlacesResult:
    """Find a metro area, state or census division in the FHFA House Price Index.

    Type part of the name, such as 'Miami' or 'Texas'. It returns the place_id that
    fhfa_get_house_prices takes, and which indexes and dates each place has.
    Keywords: city, metropolitan area, CBSA code, home prices, housing.
    """
    return await client.search_places(query)


@tool(annotations=READ_ONLY)
async def fhfa_get_house_prices(
    places: list[str],
    index: IndexName = "purchase-only",
    frequency: Frequency = "quarterly",
    seasonally_adjusted: bool = True,
    start: str | None = None,
    end: str | None = None,
) -> PricesResult:
    """Get the FHFA House Price Index for the US, states or metros, with changes.

    It shows how much house prices rose or fell, not what a house costs. `places`
    takes USA, a state (TX or Texas) or a metro code from fhfa_search_places.
    purchase-only is the headline index, from 1991, and covers the 100 largest
    metros. all-transactions adds refinancing appraisals, starts in 1975 and covers
    many more metros, without seasonal adjustment. expanded-data adds FHA loans and
    county sales records. Monthly figures exist for the US and census divisions only.
    Periods look like 2026-Q3, 2026-09 or 2026. Without dates you get the last year.
    Keywords: home prices, housing market, home values, real estate, HPI, inflation
    of houses, latest, current, history.
    """
    return await client.get_prices(
        places, index, frequency, seasonally_adjusted, start, end
    )


@tool(annotations=READ_ONLY)
async def fhfa_rank_house_prices(
    level: Level = "state",
    index: IndexName = "purchase-only",
    period: str | None = None,
    rank_by: RankBy = "year",
    order: Literal["highest", "lowest"] = "highest",
    limit: int = 10,
    seasonally_adjusted: bool = True,
) -> RankingResult:
    """Rank states, metros or census divisions by how much house prices changed.

    Use it for where home prices rose or fell the most. It compares one quarter
    (2026-Q3, or the newest) with the quarter before, a year earlier or five years
    earlier, and gives the US change too. purchase-only ranks the 100 largest metros.
    Keywords: fastest growing home prices, housing market by state, hottest metro,
    top, bottom, ranking.
    """
    return await client.rank_places(
        level, index, period, rank_by, order, limit, seasonally_adjusted
    )
