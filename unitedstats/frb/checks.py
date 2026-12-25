"""Reads Federal Reserve Board series again for check_answer."""

import re

from unitedstats.answer_check.reading import read_each
from unitedstats.answer_check.schemas import (
    Reading,
    ReadObservation,
    ReadSeries,
    Wanted,
)
from unitedstats.core.errors import NotFound
from unitedstats.core.models import Provenance
from unitedstats.frb import client

FIRST_YEAR = 1919


async def _adjusted_twin(name: str) -> str | None:
    """G.17 writes .S for .N, and G.19 drops the _N."""
    if client.release_of(name) == "G17":
        twin = re.sub(r"\.N(?=\.|$)", ".S", name)
    else:
        twin = name.replace("_N.", ".")
    if twin == name:
        return None
    try:
        found = await client.get_series([twin], FIRST_YEAR)
    except NotFound:
        return None
    return twin if found.series[0].seasonally_adjusted else None


async def _read(series_id: str, wanted: Wanted) -> tuple[ReadSeries, list[Provenance]]:
    result = await client.get_series([series_id], FIRST_YEAR)
    found = result.series[0]
    name = found.series_name
    series = ReadSeries(
        {o.period: ReadObservation(o.value) for o in found.observations},
        units=found.units,
        seasonally_adjusted=found.seasonally_adjusted,
        adjusted_twin=(
            await _adjusted_twin(name) if found.seasonally_adjusted is False else None
        ),
        place="United States",
        # The Board's own yearly G.17 figures are averages. In G.19 a year is not.
        yearly="average" if client.release_of(name) == "G17" else None,
    )
    return series, [result.provenance]


async def read_series(wanted: dict[str, Wanted]) -> Reading:
    return await read_each(wanted, _read)
