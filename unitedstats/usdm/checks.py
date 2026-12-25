"""Reads the Drought Monitor's figures again for check_answer."""

from datetime import date, timedelta
from typing import cast, get_args

from unitedstats.answer_check.periods import parts
from unitedstats.answer_check.reading import pick, read_each, split_id
from unitedstats.answer_check.schemas import (
    Reading,
    ReadObservation,
    ReadSeries,
    Wanted,
)
from unitedstats.core.errors import InvalidInput
from unitedstats.core.models import Provenance
from unitedstats.usdm import client
from unitedstats.usdm.constants import LEVELS, MEASURES, Counting, Measure, columns

FORM = "'area_percent/D1/Texas', or 'area_percent/D1-only/Texas' for one level alone"
WEEK = timedelta(days=7)


async def _read(series_id: str, wanted: Wanted) -> tuple[ReadSeries, list[Provenance]]:
    measure, name, place = split_id(series_id, 3, FORM)
    measure = pick(measure, get_args(Measure), "drought measure")
    level, dash, ending = name.upper().partition("-")
    if level not in LEVELS or (dash and ending != "ONLY"):
        raise InvalidInput(f"There is no drought level {name!r}. Write {FORM}.")
    counting: Counting = "only" if dash else "or_worse"
    days = [date.fromisoformat(p) for p in wanted.periods if parts(p).kind == "D"]
    if wanted.periods and not days:
        raise InvalidInput(
            "Drought figures are weekly. Give the date of the map as the period, such "
            "as '2026-12-22'."
        )
    (found,) = await client.find_places([place])
    start, end = client.check_dates(min(days) - WEEK if days else None, None)
    (url,) = client.requests([found], cast(Measure, measure), counting, start, end)
    table = await client.load(url, counting)
    column = 1 + list(LEVELS).index(level)
    values = {row.day: row.values[column] for row in table.rows}
    # The maps cited, those a week before, and the newest. None from a year before: the
    # map 52 weeks earlier has a later day of the month, and check_answer would take
    # the map before it.
    keep = {*days, *(day - WEEK for day in days), max(values, default=None)}
    label = columns(counting)[column]
    series = ReadSeries(
        {
            f"{day}": ReadObservation(value)
            for day, value in values.items()
            if not days or day in keep
        },
        units=MEASURES[cast(Measure, measure)][1],
        place="United States" if found.place_id == "US" else found.name,
        title=f"U.S. Drought Monitor, {label.replace('_', ' ')}",
        yearly="unknown",
        note="Each map is dated on a Tuesday. Cite that date.",
    )
    return series, client.provenance([table], None)


async def read_series(wanted: dict[str, Wanted]) -> Reading:
    return await read_each(wanted, _read)
