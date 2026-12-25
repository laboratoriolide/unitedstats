"""The price index for any period, from the monthly CPI."""

from typing import Literal, NamedTuple

from unitedstats.answer_check.periods import parts, period_end, write
from unitedstats.answer_check.schemas import ReadSeries
from unitedstats.core.errors import InvalidInput, NotFound

Index = Literal["CPI-U", "C-CPI-U"]
NAMES = {
    "CPI-U": "Consumer Price Index for All Urban Consumers (CPI-U), all items",
    "C-CPI-U": "Chained Consumer Price Index (C-CPI-U), all items",
}
ADJUSTED, NOT_ADJUSTED, CHAINED = "CUSR0000SA0", "CUUR0000SA0", "SUUR0000SA0"
SERIES = {"CPI-U": (NOT_ADJUSTED, ADJUSTED), "C-CPI-U": (CHAINED,)}


class Price(NamedTuple):
    value: float
    months: str
    missing: list[str]  # months BLS never published


def months_of(period: str, stock: bool = False) -> list[str]:
    """The months a figure is about. An amount on a date, a stock, has the last one."""
    year, kind, number = parts(period)
    if kind == "R" and number == 1:
        raise InvalidInput(
            f"{period} joins two years, so it is not clear whose prices it is in."
        )
    if kind in "DM":
        return [period[:7]]
    if kind == "F":
        months = [write(year - 1, "M", m) for m in (10, 11, 12)]
        months += [write(year, "M", m) for m in range(1, 10)]
    elif kind in "QH":
        size = 3 if kind == "Q" else 6
        months = [
            write(year, "M", m)
            for m in range(size * (number - 1) + 1, size * number + 1)
        ]
    else:
        # 5-year ACS estimates are in dollars of their last year.
        months = [write(year, "M", m) for m in range(1, 13)]
    return months[-1:] if stock else months


def average(index: ReadSeries, months: list[str]) -> Price:
    """The index over the months. BLS does the same for the year 2025, which has no
    October: bls.gov/cpi/additional-resources/2025-federal-government-shutdown-impact-cpi-faq.htm
    """
    known = {m: o.value for m, o in index.observations.items() if o.value is not None}
    newest = max((m for m in known if parts(m).kind == "M"), key=period_end, default="")
    values = [known[m] for m in months if m in known]
    missing = [m for m in months if m not in known]
    span = months[0] if len(months) == 1 else f"{months[0]} to {months[-1]}"
    if months[-1] > newest:
        raise NotFound(
            f"BLS has not published the price index for all of {span}. The newest "
            f"month is {newest or 'not known'}."
        )
    if len(missing) > 1 or not values:
        raise NotFound(
            f"BLS publishes no price index for {span}"
            + (". Choose the month before or after." if len(months) == 1 else ".")
        )
    return Price(sum(values) / len(values), span, missing)
