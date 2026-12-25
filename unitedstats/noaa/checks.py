"""Reads NOAA's climate figures again for check_answer."""

from typing import cast, get_args

from unitedstats.answer_check.reading import read_each, split_id
from unitedstats.answer_check.schemas import (
    Reading,
    ReadObservation,
    ReadSeries,
    Wanted,
)
from unitedstats.core.errors import InvalidInput
from unitedstats.core.models import Provenance
from unitedstats.noaa import client, constants
from unitedstats.noaa.constants import MEASURES, MeasureName, Span

FIRST_YEAR = 1895
FIELDS = ("departure", "percent_of_normal")


async def _read(series_id: str, wanted: Wanted) -> tuple[ReadSeries, list[Provenance]]:
    measure, span, place = split_id(
        series_id, 3, "measure/span/place, such as 'precipitation/fall/Texas'"
    )
    name, _, field = measure.lower().partition("-")
    if name not in MEASURES or (field and field not in FIELDS):
        raise InvalidInput(
            f"NOAA has no measure {measure!r}. Use {', '.join(MEASURES)}, alone or "
            f"followed by -{' or -'.join(FIELDS)}."
        )
    if span.lower() not in get_args(Span):
        raise InvalidInput(f"No span {span!r}. Use {', '.join(get_args(Span))}.")
    if field == "percent_of_normal" and name != "precipitation":
        raise InvalidInput("percent_of_normal is for precipitation only.")
    result = await client.get_climate(
        [place],
        cast(MeasureName, name),
        cast(Span, span.lower()),
        None,
        FIRST_YEAR,
        None,
    )
    found = result.places[0]
    series = ReadSeries(
        {
            o.period: ReadObservation(getattr(o, field or "value"))
            for o in found.observations
        },
        units="Percent" if field == "percent_of_normal" else result.units,
        # A question about a region does not always name it.
        place="United States"
        if found.place_id == "US"
        else None
        if found.name in constants.REGIONS.values()
        else found.name,
    )
    return series, result.provenance


async def read_series(wanted: dict[str, Wanted]) -> Reading:
    return await read_each(wanted, _read)
