"""Reads BTS figures again for check_answer."""

from typing import Literal, cast

from unitedstats.answer_check.reading import pick, read_each
from unitedstats.answer_check.schemas import (
    Reading,
    ReadObservation,
    ReadSeries,
    Wanted,
)
from unitedstats.bts.client import fetch
from unitedstats.bts.constants import SERIES, Name
from unitedstats.bts.transport import period_of, read
from unitedstats.core.errors import InvalidInput
from unitedstats.core.models import Provenance

ADJUSTED = "-adjusted"


async def _read(series_id: str, wanted: Wanted) -> tuple[ReadSeries, list[Provenance]]:
    """'air_passengers', or 'air_passengers-adjusted' if seasonally adjusted."""
    wants_adjusted = series_id.strip().lower().endswith(ADJUSTED)
    plain = series_id.strip()[: -len(ADJUSTED)] if wants_adjusted else series_id
    name = cast(Name, pick(plain, SERIES, "BTS series"))
    series = SERIES[name]
    adjusted = wants_adjusted or series.always_adjusted
    if wants_adjusted and not (series.adjusted or series.always_adjusted):
        raise InvalidInput(f"BTS has no seasonally adjusted version of {name}.")
    fields = (series.adjusted,) if adjusted and series.adjusted else series.fields
    table = await fetch(series.dataset)
    # The server has no yearly figure for a rate, and a mean of its parts is not one.
    yearly: Literal["average", "sum", "unknown"] = (
        "sum" if series.adds_up and not adjusted else "unknown"
    )
    found = ReadSeries(
        {
            period_of(month, series): ReadObservation(value)
            for month, value in read(table, series, fields).items()
        },
        units=series.units,
        seasonally_adjusted=adjusted,
        adjusted_twin=f"{name}{ADJUSTED}" if series.adjusted and not adjusted else None,
        place="United States",
        title=series.title,
        yearly=yearly,
    )
    return found, [table.provenance]


async def read_series(wanted: dict[str, Wanted]) -> Reading:
    return await read_each(wanted, _read)
