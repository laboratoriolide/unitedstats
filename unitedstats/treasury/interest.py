from collections import defaultdict
from typing import Literal

from unitedstats.core.errors import NotFound, UpstreamError
from unitedstats.treasury import constants
from unitedstats.treasury.client import (
    Request,
    check_range,
    check_size,
    cite,
    fetch,
    fiscal_year,
    month_filter,
    number,
    optional,
    select,
)
from unitedstats.treasury.schemas import (
    InterestResult,
    InterestRow,
    RateResult,
    RateRow,
)

Frequency = Literal["month", "fiscal_year"]


def resolve_rates(start: str | None, end: str | None) -> Request:
    start, end = check_range(start, end, "month")
    if start is None and end is None:
        # A month has about 16 lines, so this always holds the newest one whole.
        return Request(constants.RATES, sort="-record_date,src_line_nbr", size=100)
    return Request(constants.RATES, month_filter(start, end))


async def get_rates(
    start: str | None, end: str | None, security: str | None
) -> RateResult:
    raw, provenance = await fetch(resolve_rates(start, end))
    if not raw:
        raise NotFound(
            f"{constants.RATES.title} has nothing for that period. It starts in "
            f"{constants.RATES.since}, and each month appears early in the next."
        )
    newest = max(str(r["record_date"]) for r in raw)
    if start is None and end is None:
        raw = [r for r in raw if r["record_date"] == newest]
    names = sorted({str(r["security_desc"]) for r in raw})
    if security is not None:
        wanted = security.strip().lower()
        raw = [r for r in raw if wanted in str(r["security_desc"]).lower()]
        if not raw:
            raise NotFound(
                f"No security matches {security!r}. Use: {'; '.join(names)}."
            )
    order = sorted(raw, key=lambda r: int(str(r["src_line_nbr"])))
    return RateResult(
        rows=check_size(
            [
                RateRow(
                    month=str(r["record_date"])[:7],
                    security_type=str(r["security_type_desc"]),
                    security=str(r["security_desc"]),
                    rate=optional(r, "avg_interest_rate_amt"),
                )
                for r in sorted(
                    order, key=lambda r: str(r["record_date"]), reverse=True
                )
            ]
        ),
        units="Percent per year",
        citation=cite(constants.RATES, newest[:7], provenance),
        warnings=[
            (
                "The average rate on debt already issued, not what Treasury pays to "
                "borrow today and not a market yield."
            ),
            (
                "The totals leave out inflation-protected securities (TIPS) and "
                "floating rate notes."
            ),
        ],
        provenance=provenance,
    )


def resolve_interest(
    frequency: Frequency, start: str | None, end: str | None
) -> tuple[Request, str | None, str | None]:
    start, end = check_range(start, end, frequency)
    if frequency == "month":
        return Request(constants.INTEREST, month_filter(start, end)), start, end
    first = start and f"{int(start) - 1}-10"
    return (
        Request(constants.INTEREST, month_filter(first, end and f"{end}-09")),
        start,
        end,
    )


async def get_interest(
    frequency: Frequency, start: str | None, end: str | None
) -> InterestResult:
    request, start, end = resolve_interest(frequency, start, end)
    raw, provenance = await fetch(request)
    amount = "month_expense_amt" if frequency == "month" else "fytd_expense_amt"

    sums: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    for row in raw:
        part = str(row["expense_catg_desc"])
        if part not in (constants.PUBLIC_ISSUES, constants.GOVERNMENT_ACCOUNTS):
            raise UpstreamError(f"Treasury added a kind of interest expense: {part}.")
        sums[str(row["record_date"])[:7]][part] += number(row, amount)

    periods: dict[str, InterestRow] = {}
    for month in sorted(sums):
        # For a fiscal year, each month replaces the one before.
        year = fiscal_year(month)
        yearly = frequency == "fiscal_year"
        public = round(sums[month][constants.PUBLIC_ISSUES], 2)
        accounts = round(sums[month][constants.GOVERNMENT_ACCOUNTS], 2)
        periods[str(year) if yearly else month] = InterestRow(
            period=f"FY{year}" if yearly else month,
            total=round(public + accounts, 2),
            public_issues=public,
            government_accounts=accounts,
            months=(int(month[5:]) - 10) % 12 + 1 if yearly else 1,
        )
    rows = select(periods, start, end, constants.INTEREST)
    return InterestResult(
        rows=rows,
        units="U.S. dollars",
        citation=cite(constants.INTEREST, max(sums), provenance),
        warnings=[
            "UnitedStats added up Treasury's lines by security to get these totals.",
            (
                "This is gross interest, which includes what the government pays its own "
                "trust funds. Net interest, the budget figure, is smaller: see "
                "treasury_get_budget_breakdown."
            ),
            *(
                f"{r.period} is not over: it covers {r.months} of 12 months."
                for r in rows
                if frequency == "fiscal_year" and r.months < 12
            ),
        ],
        provenance=provenance,
    )
