"""Periods as `CitedFigure` writes them, and how they relate to each other."""

import calendar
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


NAMES = {name: n for n, name in enumerate(calendar.month_name) if name}
SHORT = {name: n for n, name in enumerate(calendar.month_abbr) if name} | {"Sept": 9}
# "may" and "march" are verbs, and "May I ask" is not the month.
MONTH = re.compile(
    r"\b(?:(May(?! (?:I|we|you)\b)|March)|(?i:("
    + "|".join(n for n in NAMES if n not in ("May", "March"))
    + r"))|("
    + "|".join(sorted(SHORT.keys() - {"May"}, key=len, reverse=True))
    + r")\.?)(?!\w)"
)
# What can stand between a month and its year: "October 5 and November 2026".
JOIN = re.compile(
    r"(?:[\s,\N{EN DASH}-]|\b(?:and|or|to|through|vs\.?|of)\b|\b\d\d?\b)+"
)
YEAR = re.compile(r"(?:19|20)\d\d\b")
ORDINALS = {"first": 1, "second": 2, "third": 3, "fourth": 4}
QUARTER = re.compile(
    r"\b(?:Q([1-4])|(first|second|third|fourth) quarter)(?:,? (?:of )?((?:19|20)\d\d))?",
    re.IGNORECASE,
)


def _year_after(text: str) -> int | None:
    """The year of a month that ends where the text starts, past other months."""
    while text:
        if joined := JOIN.match(text):
            text = text[joined.end() :]
        elif year := YEAR.match(text):
            return int(year[0])
        elif month := MONTH.match(text):
            text = text[month.end() :]
        else:
            break
    return None


def asked(question: str, kind: str) -> set[tuple[int | None, int]]:
    """(year, number) of the months or quarters a question names; the year may be None.

    A day is asked for by its month.
    """
    if kind == "Q":
        if re.search(r"\bfiscal\b|\bFY", question, re.IGNORECASE):
            return set()  # They are not calendar quarters.
        written = re.findall(r"\b(\d{4})[- ]Q([1-4])\b", question)
        question = re.sub(r"\b\d{4}[- ]Q[1-4]\b", " ", question)
        found: set[tuple[int | None, int]] = {(int(y), int(n)) for y, n in written}
        for number, name, year in QUARTER.findall(question):
            quarter = int(number) if number else ORDINALS[name.lower()]
            found.add((int(year) if year else None, quarter))
        return found
    if kind not in "MD":
        return set()
    months = re.findall(r"\b(\d{4})-(0[1-9]|1[0-2])\b", question)
    result: set[tuple[int | None, int]] = {(int(y), int(m)) for y, m in months}
    for match in MONTH.finditer(question):
        name = match[1] or match[2] or match[3]
        number = NAMES.get(name.capitalize()) or SHORT[name]
        result.add((_year_after(question[match.end() :]), number))
    return result
