from fastmcp.tools import tool

from unitedstats.usaspending import client
from unitedstats.usaspending.constants import AwardType, Frequency, Location, RankBy
from unitedstats.usaspending.schemas import RankResult, SpendingResult

READ_ONLY = {"readOnlyHint": True}


@tool(annotations=READ_ONLY)
async def usaspending_get_awards(
    agency: str | None = None,
    state: str | None = None,
    country: str | None = None,
    location: Location = "place_of_performance",
    frequency: Frequency = "fiscal_year",
    start_year: int | None = None,
    end_year: int | None = None,
) -> SpendingResult:
    """Get federal awards over time: contracts, grants, direct payments and loans.

    For the whole government, one agency ('NASA'), one state or one country, since
    fiscal 2008. `location` says whether the place is where the money is used or where
    the recipient is. Years are fiscal years, October to September, also with frequency
    'quarter' or 'month'. The 10 newest years by default.
    Keywords: federal contracts, federal grants, contractors, foreign aid, foreign
    assistance, USAID, US government money in Ecuador, federal money by state.
    """
    return await client.get_spending(
        agency, state, country, location, frequency, start_year, end_year
    )


@tool(annotations=READ_ONLY)
async def usaspending_rank_awards(
    by: RankBy,
    fiscal_year: int | None = None,
    agency: str | None = None,
    state: str | None = None,
    country: str | None = None,
    location: Location = "place_of_performance",
    award_type: AwardType | None = None,
    limit: int = 20,
) -> RankResult:
    """Rank agencies, states or countries by the federal awards of one fiscal year.

    By default the last full fiscal year. To see which agencies spend in a place, rank
    by agency and give the state or country. To see where an agency spends, rank by
    state or country and give the agency. `award_type` keeps one kind, such as
    'contracts' or 'grants'.
    Keywords: which agency awards the most contracts, which states get the most
    federal money, which countries receive the most foreign aid, top recipients.
    """
    return await client.rank(
        by, fiscal_year, agency, state, country, location, award_type, limit
    )
