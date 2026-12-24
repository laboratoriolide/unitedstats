"""Reads BLS series again for check_answer."""

import os
from datetime import UTC, datetime

from unitedstats.answer_check.schemas import Reading, ReadObservation, ReadSeries
from unitedstats.bls import client, constants
from unitedstats.bls.series import BY_ID, SERIES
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
    known = BY_ID.get(series_id)
    if known is None or known.seasonally_adjusted:
        return None
    return next(
        (
            s.series_id
            for s in SERIES
            if s.title == known.title and s.seasonally_adjusted
        ),
        None,
    )


async def read_series(series_ids: list[str], years: set[int]) -> Reading:
    asked = {s: s.strip().upper() for s in series_ids}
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
    found = {}
    for given, series_id in asked.items():
        if series_id in observations:
            known = BY_ID.get(series_id)
            found[given] = ReadSeries(
                observations=observations[series_id],
                units=known.units if known else None,
                seasonally_adjusted=known.seasonally_adjusted if known else None,
                adjusted_twin=_adjusted_twin(series_id),
                # Every series in the curated list is national.
                national=True if known else None,
            )
    return Reading(found, provenance)
