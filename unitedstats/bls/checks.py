"""Reads BLS series again for check_answer."""

import os
from datetime import UTC, datetime

from unitedstats.answer_check.periods import parts
from unitedstats.answer_check.schemas import (
    Reading,
    ReadObservation,
    ReadSeries,
    Wanted,
)
from unitedstats.bls import client, constants
from unitedstats.bls.catalogue import REGIONS, describe
from unitedstats.bls.series import BY_ID, SERIES
from unitedstats.census.questions import states
from unitedstats.core.errors import NotFound


def _windows(years: set[int], max_years: int) -> list[tuple[int, int]]:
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
    # In IDs built from codes, the third letter is the adjustment.
    return f"{series_id[:2]}S{series_id[3:]}"


def _place(title: str) -> str:
    if named := states(title):
        return named[0]
    return next((r for r in REGIONS.values() if title.endswith(f", {r}")), None) or (
        "United States"
    )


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
    for start, end in _windows(years, tier.max_years) if valid else []:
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
            seasonally_adjusted=known.seasonally_adjusted if known else None,
            adjusted_twin=_adjusted_twin(series_id),
            place=_place(known.title) if known else None,
            yearly_average=True,
        )
    return reading
