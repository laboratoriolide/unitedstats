from fastmcp.tools import tool

from unitedstats.fdic import banks, industry
from unitedstats.fdic.constants import Frequency
from unitedstats.fdic.schemas import (
    BanksResult,
    FailuresResult,
    FinancialsResult,
    IndustryResult,
    LocalDepositsResult,
)

READ_ONLY = {"readOnlyHint": True}


@tool(annotations=READ_ONLY)
async def fdic_search_banks(
    name: str | None = None,
    state: str | None = None,
    include_closed: bool = False,
    limit: int = 10,
) -> BanksResult:
    """Find a US bank by name, or list the largest banks of the country or a state.

    It gives each bank's FDIC certificate number, which fdic_get_bank_financials
    takes, with its city, holding company, regulator, assets and deposits. Leave out
    `name` for the largest banks. `state` (TX or Texas) is where the head office is.
    `include_closed` adds banks that failed or merged, such as Silicon Valley Bank.
    Keywords: biggest banks, top banks by assets, bank ranking, find a bank, cert.
    """
    return await banks.search_banks(name, state, include_closed, limit)


@tool(annotations=READ_ONLY)
async def fdic_get_bank_financials(
    certs: list[int], start: str | None = None, end: str | None = None
) -> FinancialsResult:
    """Get the quarterly financial figures of up to 10 banks, by certificate number.

    Assets, deposits, uninsured deposits, loans, equity, net income, return on assets,
    net interest margin, noncurrent loans, charge-offs, capital ratio, offices and
    employees, since 1984. fdic_search_banks gives the numbers. Write start and end as
    '2026-Q3'. Without them you get each bank's last 8 quarters.
    Keywords: call report, balance sheet, profit of a bank, earnings, compare banks.
    """
    return await banks.get_financials(certs, start, end)


@tool(annotations=READ_ONLY)
async def fdic_get_industry(
    frequency: Frequency = "quarter",
    state: str | None = None,
    start: str | None = None,
    end: str | None = None,
) -> IndustryResult:
    """Get totals for all US banks: how many there are, assets, deposits and profits.

    'quarter' covers every FDIC-insured bank and savings institution since 1984, with
    start and end like '2026-Q3'. 'year' covers commercial banks only, with their
    branches, since 1934, with start and end like '2025'. `state` keeps the banks with
    their head office there. Without dates you get the last 8 quarters or 10 years.
    Keywords: banking industry, banking system, number of banks, bank branches, bank
    profits, net income, loans, equity, quarterly banking profile.
    """
    return await industry.get_industry(frequency, state, start, end)


@tool(annotations=READ_ONLY)
async def fdic_get_failures(
    start_year: int | None = None,
    end_year: int | None = None,
    state: str | None = None,
    include_assistance: bool = False,
    limit: int = 25,
) -> FailuresResult:
    """Get US bank failures since 1934: how many each year, and which banks.

    Each bank has its date, assets, deposits, who took it over and the estimated loss
    to the insurance fund. Without years you get the last 10. `include_assistance`
    adds banks that got help and stayed open, as in 2008. `limit` caps the list of
    banks, never the counts.
    Keywords: failed banks, bank collapse, bank closures, banking crisis, savings and
    loan crisis, Silicon Valley Bank, First Republic, deposit insurance.
    """
    return await industry.get_failures(
        start_year, end_year, state, include_assistance, limit
    )


@tool(annotations=READ_ONLY)
async def fdic_get_local_deposits(
    state: str,
    county: str | None = None,
    year: int | None = None,
    limit: int = 25,
) -> LocalDepositsResult:
    """Get bank deposits and branches in a state or county, with market shares.

    Counted at every branch each June 30 since 1994; the newest year by default. It
    says which banks hold the most deposits there, wherever their head office is.
    Write the county as 'Miami-Dade', and a Virginia city as 'Richmond City'.
    Keywords: summary of deposits, market share, branches in a county, local banks,
    concentration, dominant bank.
    """
    return await industry.get_local_deposits(state, county, year, limit)
