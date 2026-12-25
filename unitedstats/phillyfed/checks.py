"""Reads a past jobs report again for check_answer."""

from math import isnan

from unitedstats.answer_check.reading import read_each, split_id
from unitedstats.answer_check.schemas import (
    Reading,
    ReadObservation,
    ReadSeries,
    Wanted,
)
from unitedstats.core.errors import InvalidInput
from unitedstats.core.models import Provenance
from unitedstats.phillyfed import client, constants


async def _read(series_id: str, wanted: Wanted) -> tuple[ReadSeries, list[Provenance]]:
    kind, as_of = split_id(series_id, 2, "payrolls/report, such as 'payrolls/2026-11'")
    if kind.lower() != "payrolls":
        raise InvalidInput(f"No series {kind!r}. Use 'payrolls/2026-11'.")
    client.check_as_of(as_of)
    vintages, read_at, cached = await client.load()
    release = client.standing_release(vintages, as_of)
    levels = {
        month: level
        for month, level in zip(
            vintages.months, vintages.releases[release], strict=True
        )
        if not isnan(level)
    }
    first = {
        period: found[0].release
        for period in wanted.periods
        if (found := client.versions(vintages, period))
    }
    series = ReadSeries(
        {month: ReadObservation(level) for month, level in levels.items()},
        units=constants.UNITS,
        seasonally_adjusted=True,
        place="United States",
        title=f"{constants.TITLE}, as published in {release}",
        yearly="average",
        note=f"Say that this is the figure of the jobs report published in {release}.",
        release=release,
        first_releases=first,
    )
    return series, [client.provenance(read_at, cached)]


async def read_series(wanted: dict[str, Wanted]) -> Reading:
    return await read_each(wanted, _read)
