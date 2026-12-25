"""People, households and benefits in SNAP, by month or fiscal year, and its costs."""

import re
from typing import Literal

from unitedstats.core.errors import InvalidInput, NotFound
from unitedstats.fna import constants
from unitedstats.fna.constants import (
    ALL_STATES,
    FIRST_COSTS_YEAR,
    FIRST_YEAR,
    NATION,
    OTHER_PROGRAM,
    STATES,
)
from unitedstats.fna.files import (
    Figures,
    File,
    load_costs,
    load_monthly,
    provenance,
    read_year,
)
from unitedstats.fna.files import Year as YearFile
from unitedstats.fna.schemas import SnapCostResult, SnapCostRow, SnapResult, SnapRow

Frequency = Literal["fiscal_year", "month"]

DEFINITION = (
    "A fiscal year runs from October to September. Its people and households are the "
    "average of its months, not everyone who had SNAP at some time in the year; its "
    "benefits are the total."
)
PRELIMINARY = (
    "The newest fiscal year is preliminary, and its last two months can change a lot "
    "when states send final counts."
)
EXCLUDED = (
    "These figures leave out Pandemic EBT and other special benefits. The National "
    "View Summary on the same USDA page does not: it has 48.2 million people for "
    "FY2023, and this file and USDA's annual summary have 42.2 million."
)
SHUTDOWN = (
    "In the 2019 government shutdown most benefits for February 2019 were paid in "
    "January. January is too high, and February has only the few cases paid then: do "
    "not compare either with other months. The average of people for FY2019 includes "
    "that February, so it is too low."
)
EMERGENCY = (
    "Extra pandemic benefits (emergency allotments) raised the amounts from March 2020 "
    "to February 2023. Some states ended them earlier."
)
# Found by comparing the two files on 2026-12-25.
TWO_TOTALS = frozenset({2020, 2021, 2022})
DIFFERENCE = (
    "USDA's monthly file (fna_get_snap) and annual summary (fna_get_snap_costs) differ "
    "in the benefits of fiscal 2020 to 2022: the monthly file has 0.3 to 0.8 percent "
    "more. Name the one you use."
)
NOMINAL = "Dollars of each period, not adjusted for inflation."


def resolve_places(places: list[str]) -> list[str]:
    """Names as the files write them. "all states" stands for all 53 places."""
    by_name = {name.lower(): name for name in STATES}
    by_name |= {code.lower(): name for name, code in STATES.items()}
    by_name |= dict.fromkeys(("us", "usa", "u.s.", NATION.lower()), NATION)
    by_name |= {"u.s. virgin islands": "Virgin Islands"}
    names: list[str] = []
    for place in places:
        key = " ".join(place.lower().split())
        if key == ALL_STATES:
            names += STATES
        elif key in by_name:
            names.append(by_name[key])
        elif key in OTHER_PROGRAM:
            raise InvalidInput(
                f"{OTHER_PROGRAM[key]} has no SNAP. It gets a separate Nutrition "
                "Assistance grant, which these files leave out."
            )
        else:
            raise InvalidInput(
                f"{place!r} is not in USDA's file. Give a state's name or postal code, "
                f"Guam, Virgin Islands, {NATION!r} or {ALL_STATES!r}."
            )
    if not names:
        raise InvalidInput("Give at least one place.")
    return list(dict.fromkeys(names))


def check_period(text: str | None, frequency: Frequency, last: bool) -> str | None:
    """'2025' or 'FY2025' for a year; '2025-10' for a month, or '2025' for all of it."""
    if text is None:
        return None
    text = text.strip()
    if frequency == "fiscal_year":
        if match := re.fullmatch(r"(?:FY ?)?(\d{4})", text, re.IGNORECASE):
            return f"FY{match[1]}"
        raise InvalidInput(f"{text!r} is not a fiscal year. Write it as '2025'.")
    if re.fullmatch(r"\d{4}", text):
        return f"{text}-{'12' if last else '01'}"
    if re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", text):
        return text
    raise InvalidInput(f"{text!r} is not a month. Write it as '2025-10'.")


def fiscal_year_of(period: str) -> int:
    if period.startswith("FY"):
        return int(period[2:])
    return int(period[:4]) + (period[5:] >= "10")


def _whole(value: float | None) -> int | None:
    return None if value is None else round(value)


def _cents(value: float | None) -> float | None:
    return None if value is None else round(value, 2)


def _row(place: str, period: str, found: Figures) -> SnapRow:
    return SnapRow(
        place=place,
        period=period,
        persons=_whole(found.persons),
        households=_whole(found.households),
        benefits=_whole(found.benefits),
        benefit_per_person=_cents(found.per_person),
        benefit_per_household=_cents(found.per_household),
        months=found.months,
    )


async def read_years(
    first: int, last: int
) -> tuple[File, dict[int, str], dict[int, YearFile]]:
    """The workbooks from one fiscal year to another, and the years there are."""
    file, members = await load_monthly()
    years = {
        year: await read_year(file, name, year)
        for year, name in members.items()
        if first <= year <= last
    }
    return file, members, years


def _periods(years: dict[int, YearFile], frequency: Frequency) -> list[str]:
    """Those with national figures, newest first."""
    yearly = frequency == "fiscal_year"
    found = {
        period
        for year in years.values()
        for period in year.places[NATION]
        if period.startswith("FY") == yearly
    }
    return sorted(found, reverse=True)


async def get_snap(
    places: list[str] | None = None,
    frequency: Frequency = "fiscal_year",
    start: str | None = None,
    end: str | None = None,
) -> SnapResult:
    names = resolve_places(places or [NATION])
    start = check_period(start, frequency, last=False)
    end = check_period(end, frequency, last=True)
    if start and end and start > end:
        raise InvalidInput("start is after end.")
    if start and fiscal_year_of(start) < FIRST_YEAR:
        raise InvalidInput(
            f"The figures by state and month start in fiscal {FIRST_YEAR} (October "
            f"{FIRST_YEAR - 1}). fna_get_snap_costs has the nation by year since "
            f"{FIRST_COSTS_YEAR}."
        )
    _, members = await load_monthly()
    newest = max(members)
    last_year = min(fiscal_year_of(end), newest) if end else newest
    few = len(names) <= constants.FEW_PLACES
    yearly = frequency == "fiscal_year"
    count = 1
    if few:
        count = constants.DEFAULT_YEARS if yearly else constants.DEFAULT_MONTHS
    # Thirteen months touch up to three fiscal years.
    back = count - 1 if yearly else 2
    first_year = fiscal_year_of(start) if start else last_year - back
    file, _, years = await read_years(first_year, last_year)
    periods = [
        period
        for period in _periods(years, frequency)
        if (start or "") <= period <= (end or "FY9999")
    ]
    if not start:
        periods = periods[:count]
    if not periods:
        raise NotFound(
            f"USDA's file has nothing for those dates. It covers fiscal {FIRST_YEAR} "
            f"to {newest}, and the newest year may have only some months."
        )
    if len(periods) * len(names) > constants.MAX_ROWS:
        raise InvalidInput(
            f"That is {len(periods) * len(names):,} rows, and the limit is "
            f"{constants.MAX_ROWS}. Ask for fewer places or periods, or for fiscal "
            "years instead of months."
        )
    rows, missing = [], []
    for period in periods:
        found = years[fiscal_year_of(period)].places
        group = [
            _row(name, period, found[name][period])
            for name in names
            if period in found[name]
        ]
        missing += [f"{name} {period}" for name in names if period not in found[name]]
        rows += sorted(group, key=lambda row: -(row.persons or 0))

    used = {fiscal_year_of(period) for period in periods}
    warnings = [DEFINITION, NOMINAL] if frequency == "fiscal_year" else [NOMINAL]
    if newest in used:
        warnings.append(PRELIMINARY)
    warnings += [
        f"{row.period} is not over: it covers {row.months} of 12 months. Do not "
        "compare its benefits with those of a full year."
        for row in rows[:1]
        if frequency == "fiscal_year" and row.months < 12
    ]
    if any(year >= 2020 for year in used):
        warnings.append(EXCLUDED)
    if 2019 in used and (
        frequency == "fiscal_year" or {"2019-01", "2019-02"} & set(periods)
    ):
        warnings.append(SHUTDOWN)
    if any("2020-03" <= p <= "2023-02" for p in periods) or (
        frequency == "fiscal_year" and used & {2020, 2021, 2022, 2023}
    ):
        warnings.append(EMERGENCY)
    if used & TWO_TOTALS:
        warnings.append(DIFFERENCE)
    if len(names) > constants.FEW_PLACES:
        warnings.append(
            "States differ in population, so the ones with most people in SNAP are "
            "mostly the largest. For a rate, divide with calc_per_person."
        )
    if missing:
        warnings.append(f"USDA gives no figure for {', '.join(missing[:20])}.")
    dates = [d for year in used if (d := years[year].as_of)]
    as_of = f"{max(dates)}" if dates else None
    return SnapResult(
        rows=rows,
        data_as_of=as_of,
        citation=_cite(
            "SNAP Data Tables, state participation and benefits", as_of, file
        ),
        warnings=warnings,
        provenance=provenance(file),
    )


def _cite(title: str, as_of: str | None, file: File) -> str:
    dated = f", data as of {as_of}" if as_of else ""
    return (
        f"{constants.AGENCY}, {title}{dated}, {constants.PAGE}, retrieved "
        f"{file.download.retrieved_at:%Y-%m-%d}."
    )


async def get_costs(
    start_year: int | None = None, end_year: int | None = None
) -> SnapCostResult:
    if start_year and end_year and start_year > end_year:
        raise InvalidInput("start_year is after end_year.")
    file, costs = await load_costs()
    last = end_year or max(costs.years)
    first = start_year or last - constants.DEFAULT_COST_YEARS + 1
    years = sorted((y for y in costs.years if first <= y <= last), reverse=True)
    if not years:
        raise NotFound(
            f"USDA's summary covers fiscal {min(costs.years)} to {max(costs.years)}. "
            "fna_get_snap can have the benefits of a newer year."
        )
    warnings = [DEFINITION, NOMINAL]
    if max(costs.years) in years:
        warnings.append("USDA can still revise these figures.")
    if 2019 in years:
        warnings.append(SHUTDOWN)
    if set(years) & {2020, 2021, 2022, 2023}:
        warnings.append(EMERGENCY)
    if TWO_TOTALS & set(years):
        warnings.append(DIFFERENCE)
    if any(1975 <= year <= 1982 for year in years):
        warnings.append(
            "Figures for 1975 to June 1982 include Puerto Rico, which then left the "
            "program for a grant of its own."
        )
    as_of = f"{costs.as_of}" if costs.as_of else None
    return SnapCostResult(
        rows=[
            SnapCostRow(
                period=f"FY{year}",
                persons_thousands=round(cost.persons_thousands, 1),
                benefit_per_person=cost.per_person,
                benefits=cost.benefits,
                other_costs=cost.other,
                total_costs=cost.total,
            )
            for year in years
            for cost in [costs.years[year]]
        ],
        data_as_of=as_of,
        citation=_cite("SNAP Participation and Costs", as_of, file),
        warnings=warnings,
        provenance=provenance(file),
    )
