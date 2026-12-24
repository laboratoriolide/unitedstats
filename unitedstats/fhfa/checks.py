"""Reads the FHFA House Price Index again for check_answer."""

from typing import cast

from unitedstats.answer_check.reading import read_each, split_id
from unitedstats.answer_check.schemas import (
    Reading,
    ReadObservation,
    ReadSeries,
    Wanted,
)
from unitedstats.core.errors import InvalidInput, NotFound
from unitedstats.core.models import Provenance
from unitedstats.fhfa import client
from unitedstats.fhfa.constants import INDEXES, IndexName

FIRST_YEAR = "1975"


async def _read(series_id: str, wanted: Wanted) -> tuple[ReadSeries, list[Provenance]]:
    index, place = split_id(series_id, 2, "index/place, such as 'purchase-only/TX'")
    adjusted = not index.lower().endswith("-nsa")
    name = index.lower().removesuffix("-nsa")
    if name not in INDEXES:
        raise InvalidInput(f"FHFA has no index {name!r}. Use {', '.join(INDEXES)}.")
    kind = cast(IndexName, name)
    result = await client.get_prices(
        [place], kind, "quarterly", adjusted, FIRST_YEAR, None
    )
    found = result.places[0]
    observations = found.observations
    if kind == "purchase-only":
        try:
            # Only the nation and the census divisions have months.
            monthly = await client.get_prices(
                [place], kind, "monthly", adjusted, FIRST_YEAR, None
            )
            observations = observations + monthly.places[0].observations
        except NotFound:
            pass
    unadjusted = INDEXES[kind].adjusted and not adjusted
    series = ReadSeries(
        {o.period: ReadObservation(o.value) for o in observations},
        units="Index",
        seasonally_adjusted=found.seasonally_adjusted,
        adjusted_twin=f"{kind}/{found.place_id}" if unadjusted else None,
        place=found.name,
    )
    return series, [result.provenance]


async def read_series(wanted: dict[str, Wanted]) -> Reading:
    return await read_each(wanted, _read)
