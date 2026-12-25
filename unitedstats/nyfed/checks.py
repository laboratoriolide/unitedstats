"""Reads New York Fed rates again for check_answer."""

from typing import cast

from unitedstats.answer_check.periods import day_windows
from unitedstats.answer_check.reading import read_each
from unitedstats.answer_check.schemas import (
    Reading,
    ReadObservation,
    ReadSeries,
    Wanted,
)
from unitedstats.core.errors import InvalidInput, NotFound
from unitedstats.core.models import Provenance
from unitedstats.nyfed import client
from unitedstats.nyfed.constants import RATES, RateId

FIELDS = {
    "value": "",
    "target_low": "Percent",
    "target_high": "Percent",
    "volume_billions": "Billions of dollars",
}


async def _read(series_id: str, wanted: Wanted) -> tuple[ReadSeries, list[Provenance]]:
    name, _, field = (part.strip() for part in series_id.partition("/"))
    name, field = name.upper(), field.lower() or "value"
    if name not in RATES or field not in FIELDS:
        raise InvalidInput(
            f"{series_id!r} is not a New York Fed rate. Use one of {', '.join(RATES)}, "
            "alone or with /target_low, /target_high or /volume_billions."
        )
    rate = cast(RateId, name)
    newest = await client.get_rates([rate])
    results = [newest]
    for start, end in day_windows(wanted.periods, wanted.changes):
        try:
            results.append(await client.get_rates([rate], start, end))
        except NotFound:
            continue
    observations = {
        day.date: ReadObservation(getattr(day, field))
        for result in results
        for day in result.rates[0].observations
    }
    if all(o.value is None for o in observations.values()):
        raise NotFound(f"The New York Fed publishes no {field} for {name}.")
    units = FIELDS[field] or RATES[rate].units
    series = ReadSeries(observations, units=units, place="United States")
    return series, [result.provenance for result in results]


async def read_series(wanted: dict[str, Wanted]) -> Reading:
    return await read_each(wanted, _read)
