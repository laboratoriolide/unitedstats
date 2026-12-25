from datetime import date, timedelta
from typing import Literal

from unitedstats.treasury import constants
from unitedstats.treasury.client import (
    DEFAULT_PERIODS,
    Request,
    check_range,
    cite,
    date_filter,
    fetch,
    month_end,
    number,
    optional,
    select,
)
from unitedstats.treasury.schemas import DebtResult, DebtRow

Frequency = Literal["day", "month_end", "fiscal_year"]

# Days read past the last month asked for: a later row proves that the month is over.
# It covers the longest run of days with no figure.
MARGIN = timedelta(days=10)


def resolve(
    frequency: Frequency, start: str | None, end: str | None
) -> tuple[Request, str | None, str | None]:
    """The request, and the first and last period to keep."""
    if frequency == "fiscal_year":
        start, end = check_range(start, end, "fiscal_year")
        return Request(constants.DEBT_YEARLY, sort="record_date"), start, end
    if frequency == "day":
        start, end = check_range(start, end, "day")
        if start is None and end is None:
            newest = Request(
                constants.DEBT_DAILY, sort="-record_date", size=DEFAULT_PERIODS
            )
            return newest, None, None
        dates = date_filter(start, end)
        return Request(constants.DEBT_DAILY, dates, "record_date"), start, end
    start, end = check_range(start, end, "month")
    if start is None and end is None:
        # 400 business days hold the 12 newest months.
        newest = Request(constants.DEBT_DAILY, sort="-record_date", size=400)
        return newest, None, None
    last = end and (date.fromisoformat(month_end(end)) + MARGIN).isoformat()
    dates = date_filter(start and f"{start}-01", last)
    return Request(constants.DEBT_DAILY, dates, "record_date"), start, end


def debt_warnings(frequency: Frequency) -> list[str]:
    warnings = [
        "Dollars of each date, not adjusted for inflation or for the size of the economy."
    ]
    if frequency == "fiscal_year":
        warnings.append(
            "Only the total. For debt held by the public, use another frequency."
        )
    return warnings


def yearly_period(day: str) -> str:
    """Until 1842 the fiscal year ended on December 31, and Treasury dated its debt
    the next day."""
    year = int(day[:4])
    return str(year - 1 if day[5:] == "01-01" else year)


async def get_debt(
    frequency: Frequency, start: str | None, end: str | None
) -> DebtResult:
    request, start, end = resolve(frequency, start, end)
    dataset = request.dataset
    raw, provenance = await fetch(request)

    periods: dict[str, DebtRow] = {}
    for row in sorted(raw, key=lambda r: str(r["record_date"])):
        day = str(row["record_date"])
        if frequency == "fiscal_year":
            key = yearly_period(day)
            periods[key] = DebtRow(
                period=f"FY{key}",
                date=day,
                total=number(row, "debt_outstanding_amt"),
                held_by_public=None,
                intragovernmental=None,
            )
            continue
        key = day if frequency == "day" else day[:7]
        # Treasury writes 0 or null for the parts where it only has the total.
        public = optional(row, "debt_held_public_amt") or None
        periods[key] = DebtRow(
            period=key,
            date=day,
            total=number(row, "tot_pub_debt_out_amt"),
            held_by_public=public,
            intragovernmental=optional(row, "intragov_hold_amt") if public else None,
        )
    if frequency == "month_end" and periods:
        # The newest month read is not known to be over.
        del periods[max(periods)]

    rows = select(periods, start, end, dataset)
    warnings = debt_warnings(frequency)
    if frequency != "fiscal_year" and any(r.held_by_public is None for r in rows):
        warnings.append(
            "Treasury publishes the split between the public and government accounts "
            "for every business day only since April 2005."
        )
    return DebtResult(
        rows=rows,
        units="U.S. dollars",
        citation=cite(dataset, rows[0].date, provenance),
        warnings=warnings,
        provenance=provenance,
    )
