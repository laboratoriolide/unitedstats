"""Periods as `CitedFigure` writes them, and how they relate to each other."""

import re
from datetime import UTC, date, datetime, timedelta
from typing import TYPE_CHECKING, NamedTuple

if TYPE_CHECKING:
    from unitedstats.answer_check.schemas import Wanted

PATTERN = (
    r"^(FY\d{4}|\d{4}-(19|20)\d\d|"
    r"\d{4}(-(0[1-9]|1[0-2])(-(0[1-9]|[12]\d|3[01]))?|-Q[1-4]|-H[12])?)$"
)
# Longest run of days without a figure, for weekends and holidays.
GAP = timedelta(days=10)
# How many periods of each kind make a year. A = year, F = fiscal year.
PER_YEAR = {"A": 1, "F": 1, "H": 2, "Q": 4, "M": 12}


class Parts(NamedTuple):
    year: int
    kind: str  # A, F, H, Q, M, D (a day) or R (a range of years)
    number: int  # for R, how many years apart the first and the last are


def parts(period: str) -> Parts:
    """'2026-11' -> (2026, 'M', 11). A range counts as its last year."""
    if period.startswith("FY"):
        return Parts(int(period[2:]), "F", 1)
    year, _, rest = period.partition("-")
    if not rest:
        return Parts(int(year), "A", 1)
    if rest[0] in "QH":
        return Parts(int(year), rest[0], int(rest[1:]))
    if len(rest) == 4:
        return Parts(int(rest), "R", int(rest) - int(year))
    if len(rest) == 5:
        return Parts(int(year), "D", int(rest.replace("-", "")))
    return Parts(int(year), "M", int(rest))


def write(year: int, kind: str, number: int) -> str:
    if kind == "A":
        return str(year)
    if kind == "F":
        return f"FY{year}"
    if kind == "R":
        return f"{year - number}-{year}"
    return f"{year}-{number:02d}" if kind == "M" else f"{year}-{kind}{number}"


def period_end(period: str) -> tuple[int, int, int]:
    """(year, month, day), to order periods of different lengths."""
    year, kind, number = parts(period)
    if kind == "D":
        return year, number // 100, number % 100
    if kind == "F":
        return year, 9, 31
    if kind == "R":
        return year, 12, 31
    return year, number * 12 // PER_YEAR[kind], 31


def year_before(day: str) -> date:
    given = date.fromisoformat(day)
    if (given.month, given.day) == (2, 29):
        given -= timedelta(days=1)
    return given.replace(year=given.year - 1)


def is_real(period: str) -> bool:
    """False for a day such as 2026-02-30."""
    if not re.match(PATTERN, period):
        return False
    if parts(period).kind != "D":
        return True
    try:
        date.fromisoformat(period)
    except ValueError:
        return False
    return True


def first_year(wanted: "Wanted", default: int) -> int:
    """The year to read from: the first one cited, or the one it is compared with."""
    years = [parts(period).year - 1 for period in wanted.periods]
    return min([default, *years])


def day_windows(periods: set[str], changes: bool) -> list[tuple[date, date]]:
    """Dates to read for the days among the periods, and for their changes."""
    today = datetime.now(UTC).date()
    windows = []
    for period in sorted(periods):
        if parts(period).kind != "D":
            continue
        ends = [date.fromisoformat(period)] + ([year_before(period)] if changes else [])
        windows += [(end - GAP, min(end, today)) for end in ends if end - GAP <= today]
    return windows
