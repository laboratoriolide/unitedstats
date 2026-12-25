"""Finds the SNAP files on their page, downloads them and reads their workbooks."""

import asyncio
import io
import re
import zipfile
from calendar import month_abbr
from datetime import date, datetime
from itertools import pairwise
from typing import Any, NamedTuple

import xlrd
from openpyxl import load_workbook
from openpyxl.utils.datetime import from_excel

from unitedstats.core import cache
from unitedstats.core.errors import UpstreamError
from unitedstats.core.http import Download, get_file, get_page
from unitedstats.core.models import Provenance
from unitedstats.fna import constants
from unitedstats.fna.constants import (
    CACHE_SECONDS,
    COSTS_FILE,
    MONTHLY_FILE,
    NATION,
    PAGE,
    STATES,
    YEAR_FILE,
)

MONTHS = list(month_abbr)[1:]
# "Jan 2019 /2" points to a footnote.
MONTH_LABEL = re.compile(rf"({'|'.join(MONTHS)}) (\d{{4}})(?: */\d)?")
Rows = list[tuple[Any, ...]]


class File(NamedTuple):
    url: str
    download: Download
    cached: bool


class Figures(NamedTuple):
    persons: float | None
    households: float | None
    benefits: float | None
    per_person: float | None
    per_household: float | None
    months: int


class Year(NamedTuple):
    as_of: date | None
    # Place -> period -> figures. The fiscal year itself is 'FY2026'.
    places: dict[str, dict[str, Figures]]


class Cost(NamedTuple):
    persons_thousands: float
    per_person: float
    benefits: float
    other: float
    total: float


class Costs(NamedTuple):
    as_of: date | None
    years: dict[int, Cost]


async def load(name: str) -> File:
    page: str | None = cache.get(PAGE)
    if page is None:
        page = (await get_page(PAGE)).content.decode("utf-8", "replace")
    link = re.search(rf'href="(?:{re.escape(constants.SITE)})?(/[^"]*/{name})"', page)
    if not link:
        raise UpstreamError(f"{PAGE} no longer links to the file this tool reads.")
    cache.put(PAGE, page, CACHE_SECONDS)
    url = constants.SITE + link[1]
    hit: Download | None = cache.get(url)
    if hit is not None:
        return File(url, hit, True)
    download = await get_file(url)
    cache.put(url, download, CACHE_SECONDS)
    return File(url, download, False)


def provenance(file: File) -> Provenance:
    return Provenance(
        source="usda-fna",
        url=file.url,
        queried_at=file.download.retrieved_at,
        cached=file.cached,
        licence=constants.LICENCE,
    )


def _sheets(content: bytes, name: str) -> list[Rows]:
    if name.endswith(".xlsx"):
        book = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        return [list(sheet.iter_rows(values_only=True)) for sheet in book.worksheets]
    old = xlrd.open_workbook(file_contents=content)
    return [[tuple(s.row_values(i)) for i in range(s.nrows)] for s in old.sheets()]


def _date(value: Any) -> date | None:
    """The date is a date, a number or text, depending on the year of the file."""
    if isinstance(value, (int, float)):
        value = from_excel(value)
    if isinstance(value, datetime):
        return value.date()
    for form in ("%m/%d/%Y", "%B %d, %Y"):
        try:
            return datetime.strptime(str(value).strip(), form).date()
        except ValueError:
            pass
    return None


def _number(value: Any) -> float | None:
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value or "").strip().replace(",", "")
    return None if text in ("", "--") else float(text)


def _text(value: Any) -> str:
    return " ".join(str(value or "").split())


def _columns(rows: Rows) -> dict[str, int]:
    """Where each figure is. Files up to FY2014 have the cost last."""
    for above, row in pairwise(rows):
        if [_text(c) for c in row[1:3]] != ["Household", "Persons"]:
            continue
        columns = {"households": 1, "persons": 2}
        if [_text(c) for c in row[3:6]] == ["Per Household", "Per Person", "Cost"]:
            return columns | {"per_household": 3, "per_person": 4, "benefits": 5}
        if [_text(above[3]), *map(_text, row[4:6])] == ["Cost", "Household", "Persons"]:
            return columns | {"benefits": 3, "per_household": 4, "per_person": 5}
    raise ValueError("unknown columns")


def parse_year(content: bytes, name: str, year: int) -> Year:
    places: dict[str, dict[str, Figures]] = {}
    known = {name: name for name in STATES} | {"US Summary": NATION}
    as_of = None
    try:
        for rows in _sheets(content, name):
            as_of = as_of or next((d for c in rows[0][1:] if (d := _date(c))), None)
            columns = _columns(rows)
            block: dict[str, Figures] | None = None
            for row in rows:
                label = _text(row[0])
                month = MONTH_LABEL.fullmatch(label)
                if not month and label != "Total":
                    # Regions, notes and places without SNAP end the block.
                    if label:
                        block = None
                    if label in known:
                        block = places.setdefault(known[label], {})
                    continue
                if block is None:
                    continue
                values = {key: _number(row[i]) for key, i in columns.items()}
                if values["persons"] is None and values["benefits"] is None:
                    continue
                if month:
                    period = f"{month[2]}-{MONTHS.index(month[1]) + 1:02d}"
                    number = int(month[2]) + (period[5:] >= "10")
                    if number != year:
                        raise ValueError(f"{label} in fiscal year {year}")
                    block[period] = Figures(**values, months=1)
                else:
                    block[f"FY{year}"] = Figures(**values, months=len(block))
    except Exception as exc:
        # The two libraries raise many kinds of error on a file they cannot read.
        raise UpstreamError(
            f"USDA's SNAP workbook {name} has an unexpected layout: {exc!r}"
        ) from exc
    missing = [place for place in known.values() if not places.get(place)]
    if missing:
        raise UpstreamError(
            f"USDA's SNAP workbook {name} has no figures for {', '.join(missing)}."
        )
    return Year(as_of, places)


def _members(content: bytes) -> dict[int, str]:
    """Fiscal year -> the name of its workbook in the zip."""
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            names = archive.namelist()
    except zipfile.BadZipFile as exc:
        raise UpstreamError("USDA's SNAP file is not a zip file.") from exc
    found = {}
    for name in names:
        if match := re.fullmatch(YEAR_FILE, name.rsplit("/", 1)[-1]):
            short = int(match[1])
            found[short + (1900 if short >= 69 else 2000)] = name
    if not found:
        raise UpstreamError("USDA's SNAP zip file has no workbook by fiscal year.")
    return found


async def load_monthly() -> tuple[File, dict[int, str]]:
    file = await load(MONTHLY_FILE)
    return file, _members(file.download.content)


async def read_year(file: File, name: str, year: int) -> Year:
    key = f"{file.url} {name}"
    parsed: Year | None = cache.get(key)
    if parsed is None:

        def read() -> Year:
            with zipfile.ZipFile(io.BytesIO(file.download.content)) as archive:
                return parse_year(archive.read(name), name, year)

        parsed = await asyncio.to_thread(read)
        cache.put(key, parsed, CACHE_SECONDS)
    return parsed


def parse_costs(content: bytes) -> Costs:
    as_of, years = None, {}
    try:
        for row in _sheets(content, "costs.xlsx")[0]:
            label = _text(row[0])
            if found := re.search(r"Data as of (\w+ \d+, \d{4})", label):
                as_of = _date(found[1])
            # "1982 3]" points to a footnote.
            if year := re.fullmatch(r"(\d{4})(?: \d\])?", label):
                numbers = [_number(value) for value in row[1:6]]
                if None in numbers:
                    raise ValueError(f"a figure of {label} is missing")
                years[int(year[1])] = Cost(*(n for n in numbers if n is not None))
    except Exception as exc:
        raise UpstreamError(
            f"USDA's SNAP summary has an unexpected layout: {exc!r}"
        ) from exc
    if not years:
        raise UpstreamError("USDA's SNAP summary has no years.")
    for number, cost in years.items():
        if abs(cost.benefits + cost.other - cost.total) > 1:
            raise UpstreamError(f"USDA's SNAP summary does not add up for {number}.")
    return Costs(as_of, years)


async def load_costs() -> tuple[File, Costs]:
    file = await load(COSTS_FILE)
    return file, await asyncio.to_thread(parse_costs, file.download.content)
