"""Reads past payroll and GDP figures again for check_answer."""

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
from unitedstats.phillyfed import client, constants, files, gdp


async def _payrolls(
    as_of: str, periods: set[str]
) -> tuple[ReadSeries, list[Provenance]]:
    vintages, read_at, cached = await client.load()
    release = client.standing_release(vintages, as_of)
    column = vintages.releases[release]
    first = {
        period: found[0].release
        for period in periods
        if (found := client.versions(vintages, period))
    }
    series = ReadSeries(
        {
            month: ReadObservation(level)
            for month, level in zip(vintages.months, column, strict=True)
            if not isnan(level)
        },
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


async def _growth(as_of: str, periods: set[str]) -> tuple[ReadSeries, list[Provenance]]:
    table, read_at, cached = await gdp.load()
    column = gdp.vintage(table, as_of)
    first = {
        period: found[0].vintage
        for period in periods
        if (found := gdp.versions(table, period))
    }
    series = ReadSeries(
        {
            quarter: ReadObservation(growth, or_rounded=gdp.or_rounded(column, row))
            for row, quarter in enumerate(table.periods)
            if (growth := gdp.growth(column, row)) is not None
        },
        units=constants.GDP_UNITS,
        seasonally_adjusted=True,
        place="United States",
        title=f"Growth of real {gdp.measure(as_of)}, as it stood in mid-{as_of}",
        yearly="unknown",
        note=(
            f"Say that this is BEA's estimate as it stood in the middle of {as_of}, and "
            "that growth is at an annual rate."
        ),
        release=as_of,
        first_releases=first,
    )
    return series, [client.provenance(read_at, cached, constants.GDP_FILE)]


READ = {"payrolls": _payrolls, "gdp-growth": _growth}


async def _read(series_id: str, wanted: Wanted) -> tuple[ReadSeries, list[Provenance]]:
    form = "series/month, such as 'payrolls/2026-11' or 'gdp-growth/2026-11'"
    kind, as_of = split_id(series_id, 2, form)
    if kind.lower() not in READ:
        raise InvalidInput(f"No series {kind!r}. Use {' or '.join(READ)}.")
    files.check_as_of(as_of)
    return await READ[kind.lower()](as_of, wanted.periods)


async def read_series(wanted: dict[str, Wanted]) -> Reading:
    return await read_each(wanted, _read)
