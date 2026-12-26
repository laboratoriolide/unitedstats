"""Downloads EPA's yearly files and reads them. Each has one row per place."""

import asyncio
import csv
import io
import re
import zipfile
from collections.abc import Iterable
from datetime import date
from functools import partial
from typing import NamedTuple

from unitedstats.core import cache
from unitedstats.core.errors import NotFound, UpstreamError
from unitedstats.core.http import Download, get_file
from unitedstats.core.models import Provenance
from unitedstats.core.shared import together
from unitedstats.epa.constants import (
    CACHE_SECONDS,
    CATEGORIES,
    FILE_LIST,
    FIRST_YEAR,
    FOLDER,
    IN_FILE,
    LICENCE,
    POLLUTANTS,
    STATISTICS,
    Level,
)
from unitedstats.epa.places import CODES, NAMES, county_label

NUMBERS = CATEGORIES | STATISTICS | POLLUTANTS
# Two names that EPA's files have garbled: "Ca¤on City" and "Mayagnez".
REPAIRS = (("¤", "ñ"), ("Mayagnez", "Mayagüez"))


class Area(NamedTuple):
    # As results give it: "Harris County, Texas" or "Houston-..., TX".
    label: str
    # The name of the county, or the cities of the metro area.
    name: str
    states: tuple[str, ...]
    code: str | None
    numbers: dict[str, int]


class YearFile(NamedTuple):
    url: str
    download: Download
    cached: bool
    areas: list[Area]


class Listing(NamedTuple):
    # Year -> date on which EPA made the file.
    dates: dict[int, date]

    def is_complete(self, year: int) -> bool:
        """States have until May 1 to certify the year before."""
        return self.dates[year] >= date(year + 1, 5, 1)

    @property
    def newest_complete(self) -> int:
        return max(filter(self.is_complete, self.dates))


def parse_list(content: bytes, level: Level) -> Listing:
    dates = {}
    try:
        for row in csv.DictReader(io.StringIO(content.decode("utf-8-sig"))):
            name = rf"annual_aqi_by_{IN_FILE[level]}_(\d{{4}})\.zip"
            found = re.fullmatch(name, row["Filename"])
            if found and int(row["Rows"]):
                dates[int(found[1])] = date.fromisoformat(row["Created"])
    except (KeyError, TypeError, ValueError) as exc:
        raise UpstreamError("EPA's list of files has an unexpected layout.") from exc
    listing = Listing(dates)
    if not any(map(listing.is_complete, dates)):
        raise UpstreamError("EPA's list of files has no yearly air quality index.")
    return listing


async def load_list(level: Level) -> Listing:
    file, _ = await cache.load(FILE_LIST, lambda: get_file(FILE_LIST), CACHE_SECONDS)
    return parse_list(file.content, level)


def _area(row: dict[str, str], level: Level) -> Area | None:
    numbers = {key: int(row[column]) for key, column in NUMBERS.items()}
    if level == "metro":
        name, _, codes = row["CBSA"].rpartition(", ")
        states = tuple(CODES[code] for code in codes.split("-"))
        return Area(row["CBSA"], name, states, row["CBSA Code"], numbers)
    state, county = NAMES.get(row["State"].lower()), row["County"].strip()
    # Monitors in Canada and Mexico, and movable ones, which are in no county.
    if state is None or county == "MOBILE MONITORS":
        return None
    return Area(county_label(county, state), county, (state,), None, numbers)


def parse_year(content: bytes, level: Level, year: int) -> list[Area]:
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            text = archive.read(archive.namelist()[0]).decode("utf-8-sig")
        for wrong, right in REPAIRS:
            text = text.replace(wrong, right)
        rows = list(csv.DictReader(io.StringIO(text)))
        if any(row["Year"] != str(year) for row in rows):
            raise ValueError("a row is of another year")
        areas = [area for row in rows if (area := _area(row, level))]
    except (KeyError, IndexError, TypeError, ValueError, zipfile.BadZipFile) as exc:
        raise UpstreamError(
            f"EPA's air quality file for {year} has an unexpected layout: {exc!r}"
        ) from exc
    if not areas:
        raise UpstreamError(f"EPA's air quality file for {year} is empty.")
    return areas


async def load_year(level: Level, year: int) -> YearFile:
    url = f"{FOLDER}/annual_aqi_by_{IN_FILE[level]}_{year}.zip"
    # Only the small zip is kept: the rows of 47 years take far more memory.
    file, cached = await cache.load(url, lambda: get_file(url), CACHE_SECONDS)
    areas = await asyncio.to_thread(parse_year, file.content, level, year)
    return YearFile(url, file, cached, areas)


async def load_years(level: Level, years: Iterable[int]) -> dict[int, YearFile]:
    chosen = sorted(years, reverse=True)
    files = await together([partial(load_year, level, year) for year in chosen])
    return dict(zip(chosen, files, strict=True))


def years_between(listing: Listing, first: int, last: int) -> list[int]:
    years = [year for year in listing.dates if first <= year <= last]
    if not years:
        raise NotFound(
            f"EPA has yearly air quality files for {FIRST_YEAR} to "
            f"{max(listing.dates)}, and none for the years asked."
        )
    return years


def provenance(file: YearFile) -> Provenance:
    return Provenance(
        source="epa-airdata",
        url=file.url,
        queried_at=file.download.retrieved_at,
        cached=file.cached,
        licence=LICENCE,
    )
