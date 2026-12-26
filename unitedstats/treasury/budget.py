"""Receipts, outlays and the deficit, from the Monthly Treasury Statement.

Each statement prints the months of its fiscal year and of the one before, and revises
some of them. The newest statement that prints a month wins, unless the caller asks for
the figures as they stood in an older one.
"""

from calendar import month_name
from typing import Literal

from unitedstats.core.errors import InvalidInput, NotFound
from unitedstats.treasury import constants
from unitedstats.treasury.client import (
    Request,
    check_period,
    check_range,
    cite,
    fetch,
    fiscal_year,
    month_end,
    number,
    optional,
    select,
)
from unitedstats.treasury.schemas import (
    BreakdownResult,
    BreakdownRow,
    BudgetResult,
    BudgetRow,
)

Frequency = Literal["month", "fiscal_year"]
MONTHS = {name: i for i, name in enumerate(month_name) if name}
MAX_MONTHS = 24
NOMINAL = "Dollars of each period, not adjusted for inflation."
NET_OUTLAYS = (
    "Outlays are net: fees and other offsetting collections are already taken out, so a "
    "category can be negative."
)
AS_PUBLISHED = (
    "Each month is as its own Monthly Treasury Statement gave it. Treasury can correct a "
    "month later, and the correction is in the fiscal year to date of a later statement."
)


def statement_warning(statement: str | None) -> str:
    if statement:
        return f"Figures as printed in the {statement} statement. Later ones may revise them."
    return (
        "Later statements revise earlier months, so a total can differ from the one "
        "announced at the time. Pass `statement` to see the figures of that time."
    )


def resolve_budget(
    frequency: Frequency, start: str | None, end: str | None, statement: str | None
) -> tuple[Request, str | None, str | None]:
    start, end = check_range(start, end, frequency)
    statement = check_period(statement, "month")
    until = f"record_date:lte:{month_end(statement)}" if statement else ""
    return Request(constants.BUDGET, until), start, end


async def get_budget(
    frequency: Frequency, start: str | None, end: str | None, statement: str | None
) -> BudgetResult:
    request, start, end = resolve_budget(frequency, start, end, statement)
    raw, provenance = await fetch(request)

    periods: dict[str, BudgetRow] = {}
    for row in sorted(raw, key=lambda r: str(r["record_date"])):
        printed = str(row["record_date"])[:7]
        # '1.4' is a line of the year before, '2.4' one of the statement's own year.
        before = str(row["sequence_number_cd"]).startswith("1.")
        year = fiscal_year(printed) - before
        name = str(row["classification_desc"])
        if name in MONTHS and frequency == "month":
            month = MONTHS[name]
            key = label = f"{year - (month >= 10)}-{month:02d}"
            covered = 1
        elif name == "Year-to-Date" and frequency == "fiscal_year":
            key, label = str(year), f"FY{year}"
            covered = 12 if before else (int(printed[5:]) - 10) % 12 + 1
        else:
            continue
        periods[key] = BudgetRow(
            period=label,
            receipts=number(row, "current_month_gross_rcpt_amt"),
            outlays=number(row, "current_month_gross_outly_amt"),
            deficit=number(row, "current_month_dfct_sur_amt"),
            months=covered,
            statement=printed,
        )
    if statement and not any(r.statement == statement for r in periods.values()):
        raise NotFound(
            f"There is no statement for {statement}. The API has them since 2015-03."
        )

    rows = select(periods, start, end, constants.BUDGET)
    warnings = [NOMINAL]
    warnings += [
        f"{r.period} is not over: it covers {r.months} of 12 months. Do not compare it "
        "with a full year."
        for r in rows
        if frequency == "fiscal_year" and r.months < 12
    ]
    warnings.append(statement_warning(statement))
    return BudgetResult(
        rows=rows,
        units="U.S. dollars",
        citation=cite(constants.BUDGET, max(r.statement for r in rows), provenance),
        warnings=warnings,
        provenance=provenance,
    )


def resolve_breakdown(months: list[str] | None) -> Request:
    if months is None:
        # One statement has 33 lines, so this always holds the newest one whole.
        return Request(constants.BREAKDOWN, sort="-record_date,src_line_nbr", size=100)
    wanted = sorted({check_period(m, "month") or "" for m in months})
    if not wanted or len(wanted) > MAX_MONTHS:
        raise InvalidInput(f"Give 1 to {MAX_MONTHS} months.")
    dates = ",".join(month_end(m) for m in wanted)
    return Request(constants.BREAKDOWN, f"record_date:in:({dates})")


async def get_breakdown(
    months: list[str] | None, categories: list[str] | None
) -> BreakdownResult:
    raw, provenance = await fetch(resolve_breakdown(months))
    newest = max((str(r["record_date"]) for r in raw), default="")
    if months is None:
        raw = [r for r in raw if r["record_date"] == newest]
    found = {str(r["record_date"])[:7] for r in raw}
    missing = sorted({m.strip() for m in months or []} - found)
    if not found:
        raise NotFound(
            f"No statement for {', '.join(missing)}. The API has them since "
            f"{constants.BREAKDOWN.since}, and each appears the month after."
        )

    rows: list[BreakdownRow] = []
    side = ""
    order = sorted(raw, key=lambda r: int(str(r["src_line_nbr"])))
    for row in sorted(order, key=lambda r: str(r["record_date"]), reverse=True):
        name = str(row["classification_desc"]).rstrip(":")
        if row["data_type_cd"] == "S":
            side = {"Receipts": "receipts", "Net Outlays": "outlays"}.get(name, side)
            continue
        rows.append(
            BreakdownRow(
                month=str(row["record_date"])[:7],
                side=side,
                category=name,
                month_amount=optional(row, "current_month_rcpt_outly_amt"),
                fiscal_year_to_date=optional(row, "current_fytd_rcpt_outly_amt"),
                prior_year_to_date=optional(row, "prior_fytd_rcpt_outly_amt"),
            )
        )
    names = list(dict.fromkeys(r.category for r in rows))
    if categories is not None:
        chosen = {c.strip().lower() for c in categories}
        unknown = chosen - {n.lower() for n in names}
        if unknown or not chosen:
            raise InvalidInput(
                f"Unknown categories: {', '.join(sorted(unknown)) or 'none given'}. "
                f"Use: {'; '.join(names)}."
            )
        rows = [r for r in rows if r.category.lower() in chosen]
    return BreakdownResult(
        rows=rows,
        units="U.S. dollars",
        citation=cite(constants.BREAKDOWN, newest[:7], provenance),
        warnings=[
            NOMINAL,
            NET_OUTLAYS,
            AS_PUBLISHED,
            *(f"No statement for {m}." for m in missing),
        ],
        provenance=provenance,
    )
