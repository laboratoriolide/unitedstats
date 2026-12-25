"""Reads BLS series again for check_answer."""

import os
from datetime import UTC, datetime
from typing import Literal

from unitedstats.answer_check.periods import parts
from unitedstats.answer_check.places import UNNAMED
from unitedstats.answer_check.schemas import (
    Reading,
    ReadObservation,
    ReadSeries,
    Wanted,
)
from unitedstats.bls import client, constants
from unitedstats.bls.catalogue import (
    COUNTY_JOBS_ID,
    ESTABLISHMENTS,
    JOBS,
    PAYROLL,
    PUERTO_RICO,
    REGIONS,
    STATES,
    TURNOVER,
    area_name,
    describe,
)
from unitedstats.bls.series import BY_ID, SERIES
from unitedstats.census.questions import states
from unitedstats.core.errors import NotFound


def windows(years: set[int], max_years: int) -> list[tuple[int, int]]:
    """The fewest (first year, last year) requests that cover the years."""
    this_year = datetime.now(UTC).year
    if min(years) >= this_year - 2 and max(years) <= this_year:
        # What bls_get_series asks for by default, so its cached reply can serve.
        return [(this_year - 2, this_year)]
    windows: list[tuple[int, int]] = []
    for year in sorted(years):
        if windows and year - windows[-1][0] < max_years:
            windows[-1] = (windows[-1][0], year)
        else:
            windows.append((year, year))
    return windows


def _adjusted_twin(series_id: str) -> str | None:
    known = describe(series_id)
    if known is None or known.seasonally_adjusted is not False:
        return None
    if series_id in BY_ID:
        same = (
            s.series_id
            for s in SERIES
            if s.title == known.title and s.seasonally_adjusted
        )
        return next(same, None)
    if series_id.startswith("EN"):
        return None  # Jobs and wages by county are never adjusted.
    # In IDs built from codes, the third letter is the adjustment.
    return f"{series_id[:2]}S{series_id[3:]}"


def _place(title: str) -> str:
    if named := states(title):
        return named[0]
    return next((r for r in REGIONS.values() if title.endswith(f", {r}")), None) or (
        "United States"
    )


# Surveys that state the adjustment in the third letter of every ID.
ADJUSTED = {"S": True, "U": False}
WITH_ADJUSTMENT = ("CE", "CI", "CU", "CW", "JT", "LA", "LN", "PR", "SM", "WP")
CPI_AREAS = {"0000": "United States"} | {
    f"0{n}00": REGIONS[code] for n, code in enumerate(("NE", "MW", "SO", "WE"), 1)
}
# The household and employer surveys that cover the nation only.
NATIONAL = ("CE", "LN")


def _place_in_id(series_id: str) -> str | None:
    """Where a series without a title is for, as far as the ID says it."""
    survey = series_id[:2]
    if survey in NATIONAL:
        return "United States"
    if survey in ("CU", "CW"):
        area = series_id[4:8]
        return CPI_AREAS.get(area, f"{UNNAMED}the United States (code {area})")
    if survey == "SM":
        code, area, whole = series_id[3:5], series_id[5:10], "00000"
    elif survey == "LA":
        # ST is a state; MT, CN, CT and others are parts of one.
        code, area, whole = series_id[5:7], series_id[3:5] + series_id[7:12], "ST00000"
    else:
        return None
    state = (STATES | PUERTO_RICO).get(code)
    if state is None or area == whole:
        return state
    return f"{UNNAMED}{state} (code {area})"


def yearly(series_id: str) -> Literal["average", "sum", "unknown"]:
    """How BLS makes a yearly figure from the months.

    JOLTS (Technical Note of the news release, read 2026-12-24): job openings are
    averaged, and the other levels are summed. The yearly rates divide the year's sum
    of levels by its sum of employment, which is the average of the monthly rates but
    for the last digit.
    """
    survey = series_id[:2]
    if survey == "JT":
        measure, unit = series_id[-3:-1], series_id[-1]
        if measure in ("HI", "TS", "QU", "LD", "OS") and unit == "L":
            return "sum"
        return "average" if measure in TURNOVER and unit in "LR" else "unknown"
    if match := COUNTY_JOBS_ID.fullmatch(series_id):
        # Compared with BLS's yearly file for Harris County, Texas, 2025. The weekly
        # wage of a year is its wages by its jobs, not the average of the quarters.
        ways: dict[str, Literal["average", "sum"]] = {
            JOBS: "average",
            ESTABLISHMENTS: "average",
            PAYROLL: "sum",
        }
        return ways.get(match[2], "unknown")
    # Productivity and the Employment Cost Index are partly percent changes, and BLS
    # does not make their years by averaging.
    averaged = ("CE", "CU", "CW", "LA", "LN", "PC", "SM", "WP")
    return "average" if survey in averaged else "unknown"


def place(series_id: str) -> str | None:
    known = describe(series_id)
    if known and (match := COUNTY_JOBS_ID.fullmatch(series_id)):
        return area_name(match[1])
    return _place(known.title) if known else _place_in_id(series_id)


def adjusted(series_id: str) -> bool | None:
    """Whether it is seasonally adjusted, as far as this server knows."""
    if known := describe(series_id):
        return known.seasonally_adjusted
    in_id = series_id[:2] in WITH_ADJUSTMENT
    return ADJUSTED.get(series_id[2]) if in_id else None


async def read_series(wanted: dict[str, Wanted]) -> Reading:
    this_year = datetime.now(UTC).year
    # The year before is the base of changes. This year and the last show whether a
    # newer period is out.
    years = {this_year - 1, this_year}
    for periods, _ in wanted.values():
        for period in periods:
            year = min(parts(period).year, this_year)
            years |= {year, year - 1}

    asked = {s: s.strip().upper() for s in wanted}
    valid = [s for s in asked.values() if client.SERIES_ID.fullmatch(s)]
    tier = constants.V2 if os.environ.get("BLS_API_KEY") else constants.V1
    observations: dict[str, dict[str, ReadObservation]] = {}
    provenance = []
    for start, end in windows(years, tier.max_years) if valid else []:
        try:
            result = await client.get_series(valid, start, end)
        except NotFound:
            continue
        provenance.append(result.provenance)
        for series in result.series:
            observations.setdefault(series.series_id, {}).update(
                {
                    o.period: ReadObservation(
                        o.value, o.preliminary, tuple(o.footnotes)
                    )
                    for o in series.observations
                }
            )
    reading = Reading({}, provenance, {}, {})
    for given, series_id in asked.items():
        if series_id not in observations:
            reading.errors[given] = (
                f"BLS returned no data for {given!r} in the years needed."
            )
            continue
        known = describe(series_id)
        reading.series[given] = ReadSeries(
            observations=observations[series_id],
            units=known.units if known else None,
            seasonally_adjusted=adjusted(series_id),
            adjusted_twin=_adjusted_twin(series_id),
            place=place(series_id),
            title=known.title if known else None,
            described=known is not None,
            yearly=yearly(series_id),
        )
    return reading
