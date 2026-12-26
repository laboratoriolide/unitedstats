"""Reads EPA's air quality figures again for check_answer."""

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
from unitedstats.epa.air import find_in_years, value_of
from unitedstats.epa.constants import CATEGORIES, STATISTICS
from unitedstats.epa.files import load_list, load_years, provenance
from unitedstats.epa.places import read_place

FORM = "'aqi/days_over_100/Houston, TX' or 'aqi/median_aqi/Harris County, Texas'"
UNITS = (
    dict.fromkeys([*CATEGORIES, "days_with_aqi", "days_over_100"], "Days per year")
    | dict.fromkeys(set(STATISTICS) - {"days_with_aqi"}, "Air quality index")
    | {"percent_good": "Percent of the days with an index"}
)
NOTE = (
    "Each day's index is that of the highest monitor and pollutant in the place, not an "
    "average of what its residents breathe."
)


async def _read(series_id: str, wanted: Wanted) -> tuple[ReadSeries, list[Provenance]]:
    kind, measure, place = split_id(series_id, 3, FORM)
    if kind != "aqi":
        raise InvalidInput(f"{series_id!r} is not a series_id. Write it as {FORM}.")
    measure = pick(measure, UNITS, "air quality measure")
    asked = read_place(place)
    listing = await load_list(asked.level)
    # The newest full year too, so that an answer with an old one is noticed.
    years = {listing.newest_complete}
    for period in wanted.periods:
        year, _, _ = parts(period)
        years |= {year - 1, year} if wanted.changes else {year}
    files = await load_years(asked.level, years & set(listing.dates))
    found, _ = find_in_years(asked, files)
    observations = {}
    for year, area in sorted(found.items()):
        full = listing.is_complete(year)
        observations[str(year)] = ReadObservation(
            value_of(area, measure),
            preliminary=not full,
            partial=None if full else f"{area.numbers['days_with_aqi']} days with data",
        )
    series = ReadSeries(
        observations,
        units=UNITS[measure],
        place=next(iter(found.values())).label,
        note=NOTE,
    )
    return series, [provenance(file) for file in files.values()]


async def read_series(wanted: dict[str, Wanted]) -> Reading:
    return await read_each(wanted, _read)
