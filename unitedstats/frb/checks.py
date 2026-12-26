"""Reads Federal Reserve Board series again for check_answer."""

import re

from unitedstats.answer_check.reading import read_each
from unitedstats.answer_check.schemas import (
    Reading,
    ReadObservation,
    ReadSeries,
    Wanted,
)
from unitedstats.core.models import Provenance
from unitedstats.frb import client
from unitedstats.frb.parse import Series


def _adjusted_twin(name: str, release: dict[str, Series]) -> str | None:
    """G.17 writes .S for .N, and G.19 drops the _N."""
    if client.release_of(name) == "G17":
        twin = re.sub(r"\.N(?=\.|$)", ".S", name)
    else:
        twin = name.replace("_N.", ".")
    found = release.get(twin) if twin != name else None
    return twin if found and found.seasonally_adjusted else None


async def _read(series_id: str, wanted: Wanted) -> tuple[ReadSeries, list[Provenance]]:
    name = series_id.strip().upper()
    release, provenance = await client.read_whole(name)
    found = release[name]
    published = found.published()
    if client.release_of(name) == "H15":
        # A daily rate cited for a month or a year is the Board's own average, which
        # counts days and so differs from an average of months.
        stem = name.rpartition(".")[0]
        for average in (f"{stem}.M", f"{stem}.A"):
            if average in release:
                published = release[average].published() | published
    series = ReadSeries(
        {period: ReadObservation(value) for period, value in published.items()},
        units=found.units,
        seasonally_adjusted=found.seasonally_adjusted,
        adjusted_twin=(
            _adjusted_twin(name, release)
            if found.seasonally_adjusted is False
            else None
        ),
        place="United States",
        # The Board's own yearly G.17 figures are averages. In G.19 a year is not.
        yearly="average" if client.release_of(name) == "G17" else None,
        note=client.BREAKS if wanted.changes and client.has_breaks(name) else None,
    )
    return series, [provenance]


async def read_series(wanted: dict[str, Wanted]) -> Reading:
    return await read_each(wanted, _read)
