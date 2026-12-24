from fastmcp.tools import tool

from unitedstats.treasury import budget, debt, interest
from unitedstats.treasury.schemas import (
    BreakdownResult,
    BudgetResult,
    DebtResult,
    InterestResult,
    RateResult,
)

READ_ONLY = {"readOnlyHint": True}


@tool(annotations=READ_ONLY)
async def treasury_get_debt(
    frequency: debt.Frequency = "day",
    start: str | None = None,
    end: str | None = None,
) -> DebtResult:
    """Get the US national debt: the total, the part held by the public and the rest.

    'day' covers every business day since April 1993, 'month_end' the last one of each
    month, and 'fiscal_year' the total at the end of each year since 1789. Write start
    and end as '2026-11-30', '2026-11' or '2026' to match. Without them you get the 12
    newest.
    Keywords: national debt, federal debt, public debt, debt to the penny, how much
    does the government owe.
    """
    return await debt.get_debt(frequency, start, end)


@tool(annotations=READ_ONLY)
async def treasury_get_budget(
    frequency: budget.Frequency = "fiscal_year",
    start: str | None = None,
    end: str | None = None,
    statement: str | None = None,
) -> BudgetResult:
    """Get federal receipts, outlays and the budget deficit, by month or fiscal year.

    From October 2013. Write start and end as '2026-11' for months or '2026' for fiscal
    years, which run from October to September. `statement`, such as '2026-10', gives
    the figures as that month's statement printed them, before later revisions.
    Keywords: budget deficit, surplus, federal revenue, government spending, taxes
    collected.
    """
    return await budget.get_budget(frequency, start, end, statement)


@tool(annotations=READ_ONLY)
async def treasury_get_budget_breakdown(
    months: list[str] | None = None,
    categories: list[str] | None = None,
) -> BreakdownResult:
    """Get federal receipts by source and outlays by function.

    Each month such as '2026-11' also has the fiscal year to date, so '2026-09' gives
    all of fiscal 2026. From March 2015; the newest month by default. `categories`
    keeps some lines, such as 'Net Interest' or 'Customs Duties'.
    Keywords: income taxes, corporate tax, payroll tax, customs duties, tariff revenue,
    spending on defense, Social Security, Medicare, health, veterans.
    """
    return await budget.get_breakdown(months, categories)


@tool(annotations=READ_ONLY)
async def treasury_get_interest_rates(
    start: str | None = None,
    end: str | None = None,
    security: str | None = None,
) -> RateResult:
    """Get the average interest rate on the national debt, by type of security.

    Monthly since January 2001; the newest month by default. Write start and end as
    '2026-11'. `security` keeps the names that contain it, such as 'bills' or
    'Total Interest-bearing Debt'.
    Keywords: interest rate on federal debt, Treasury bills, notes, bonds, TIPS,
    savings bonds.
    """
    return await interest.get_rates(start, end, security)


@tool(annotations=READ_ONLY)
async def treasury_get_interest_expense(
    frequency: interest.Frequency = "fiscal_year",
    start: str | None = None,
    end: str | None = None,
) -> InterestResult:
    """Get the interest the US government pays on its debt, by month or fiscal year.

    From May 2010. Write start and end as '2026-11' for months or '2026' for fiscal
    years, which run from October to September.
    Keywords: interest expense, interest payments, cost of the national debt, debt
    service.
    """
    return await interest.get_interest(frequency, start, end)
