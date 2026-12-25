"""The state files. NOAA replaces them every month and revises the last two years."""

from collections.abc import Awaitable, Callable

from unitedstats.archive.model import ArchivedFile, Reading
from unitedstats.core.http import Download, get_file
from unitedstats.noaa import client, constants, places
from unitedstats.noaa.constants import MEASURES, MeasureName


def _reader(measure: MeasureName) -> Callable[[bytes, str], Reading | None]:
    def read(content: bytes, series_id: str) -> Reading | None:
        place = places.area(series_id)
        series = (
            client.parse(content, measure, False).get(place.code) if place else None
        )
        if place is None or series is None:
            return None
        values = {
            f"{year}-{month:02}": value / 100
            for year in series.years()
            for month in range(1, 13)
            if (value := series.at(year, month)) is not None
        }
        return Reading(
            title=f"{MEASURES[measure].description}, {place.name}",
            units=MEASURES[measure].units,
            values=dict(values),
        )

    return read


def _fetcher(measure: MeasureName) -> Callable[[], Awaitable[Download]]:
    async def fetch() -> Download:
        # The name of the file has its date, so it changes every month.
        return await get_file(
            client.file_url(measure, False, await client.current_date())
        )

    return fetch


def _file(measure: MeasureName) -> ArchivedFile:
    return ArchivedFile(
        file_id=f"noaa-state-{measure.replace('_', '-')}",
        agency="National Oceanic and Atmospheric Administration",
        title=f"Monthly {measure.replace('_', ' ')} for the US, states and regions",
        url=f"{constants.FILES}/",
        read=_reader(measure),
        example_series="US",
        series_help="US, a state (TX or Texas) or a region, such as Southwest region.",
        notice=constants.NOTICE,
        fetch=_fetcher(measure),
    )


ARCHIVED = (_file("average_temperature"), _file("precipitation"))
