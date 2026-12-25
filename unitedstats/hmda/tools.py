from fastmcp.tools import tool

from unitedstats.hmda import client
from unitedstats.hmda.constants import Group
from unitedstats.hmda.schemas import HomeLoansResult


@tool(annotations={"readOnlyHint": True})
async def hmda_get_home_loans(
    places: list[str] | None = None,
    by: Group | None = None,
    start_year: int | None = None,
    end_year: int | None = None,
) -> HomeLoansResult:
    """Get mortgage applications, loans made and denial rates, yearly since 2018.

    From the reports lenders file under the Home Mortgage Disclosure Act (HMDA). It has
    the number and dollar amount of home loans made, the applications denied, withdrawn
    or incomplete, and the denial rate. It has no mortgage interest rates.
    `places`: the nation by default, a state ('TX'), a county ('Harris County, Texas'),
    a metro area by its code ('metro 26420', which fhfa_search_places finds by name) or
    'all states' for one year. `by` splits by one of loan_purpose (home purchase,
    refinancing), loan_type (FHA, VA), race, ethnicity or sex. Newest year by default.
    Keywords: home loans, mortgage lending, denied a mortgage, rejected, approval rate,
    refinance, Black, Hispanic and white applicants, lenders, homebuyers.
    """
    return await client.get_home_loans(places, by, start_year, end_year)
