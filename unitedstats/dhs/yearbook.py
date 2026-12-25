"""Reads tables of the DHS Yearbook of Immigration Statistics, printed as web pages."""

import re
from datetime import datetime
from html.parser import HTMLParser
from typing import NamedTuple

from unitedstats.core import cache
from unitedstats.core.errors import InvalidInput, UpstreamError
from unitedstats.core.http import get_page
from unitedstats.core.models import Provenance
from unitedstats.dhs import constants, countries
from unitedstats.dhs.constants import CLASS_TABLE, EDITION, TABLES, TOTAL, Measure
from unitedstats.dhs.schemas import (
    ClassResult,
    CountryClasses,
    CountryYears,
    YearbookResult,
    YearValue,
)

COUNTRY, REGION = "Country of birth", "Region of birth"
NOTE = (
    "Fiscal years run from October 1 to September 30. DHS rounds every figure to the "
    "nearest 10, so parts may not add up to the total. Countries are of birth, not of "
    "citizenship."
)
FLOW = (
    " These are people who became permanent residents that year, many of whom already "
    "lived in the US. It is not the number of immigrants living there."
)


def note(measure: Measure) -> str:
    return NOTE + (FLOW if measure == "permanent_residents" else "")


class Grid(NamedTuple):
    columns: list[str]
    # Country, region or Total -> one value per column
    rows: dict[str, list[int | None]]
    # Without regions and Total, to rank countries.
    countries: list[str]


class _Tables(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.tables: list[list[list[str]]] = []
        self._in_cell = False

    def handle_starttag(self, tag: str, attrs: object) -> None:
        if tag == "table":
            self.tables.append([])
        elif tag == "tr" and self.tables:
            self.tables[-1].append([])
        elif tag in ("td", "th") and self.tables and self.tables[-1]:
            self.tables[-1][-1].append("")
            self._in_cell = True

    def handle_endtag(self, tag: str) -> None:
        if tag in ("td", "th"):
            self._in_cell = False

    def handle_data(self, data: str) -> None:
        if self._in_cell:
            self.tables[-1][-1][-1] += data


def _number(text: str) -> int | None:
    digits = text.replace(",", "")
    return int(digits) if digits.isdecimal() else None


def parse(content: bytes) -> Grid:
    parser = _Tables()
    parser.feed(content.decode("utf-8", "replace"))
    found: dict[str, tuple[list[str], dict[str, list[int | None]]]] = {}
    for table in parser.tables:
        cells = [[" ".join(c.split()) for c in row] for row in table if row]
        if not cells or cells[0][0] not in (COUNTRY, REGION):
            continue
        rows: dict[str, list[int | None]] = {}
        for name, *values in cells[1:]:
            if len(values) != len(cells[0]) - 1 or name in rows:
                raise UpstreamError(f"The DHS table has an unexpected row: {name!r}.")
            rows[name] = [_number(v) for v in values]
        found[cells[0][0]] = (cells[0][1:], rows)
    if set(found) != {COUNTRY, REGION} or found[COUNTRY][0] != found[REGION][0]:
        raise UpstreamError("The DHS page has an unexpected layout.")
    columns, by_country = found[COUNTRY]
    if None in by_country.get(TOTAL, [None]):
        raise UpstreamError("The DHS table has no total.")
    return Grid(
        columns,
        found[REGION][1] | by_country,
        [c for c in by_country if c not in (TOTAL, "Unknown")],
    )


async def load(table: constants.Table) -> tuple[Grid, datetime, bool]:
    async def read() -> tuple[Grid, datetime]:
        page = await get_page(table.url)
        return parse(page.content), page.retrieved_at

    (grid, when), cached = await cache.load(
        table.url, read, constants.YEARBOOK_CACHE_SECONDS
    )
    return grid, when, cached


def _choose(grid: Grid, names: list[str] | None, column: int) -> list[str]:
    """The rows asked for, or the total and the largest countries."""
    if names is not None:
        return list(dict.fromkeys(countries.find(n, grid.rows) for n in names))
    ranked = sorted(grid.countries, key=lambda c: -(grid.rows[c][column] or 0))
    return [TOTAL, *ranked[: constants.TOP]]


def _citation(table: constants.Table, when: datetime) -> str:
    return (
        f"Source: U.S. Department of Homeland Security, Office of Homeland Security "
        f"Statistics, {EDITION} Yearbook of Immigration Statistics, Table "
        f"{table.number}, {table.title}, {table.url}, retrieved {when:%Y-%m-%d}."
    )


def _provenance(table: constants.Table, when: datetime, cached: bool) -> Provenance:
    return Provenance(
        source="dhs-yearbook-of-immigration-statistics",
        url=table.url,
        queried_at=when,
        cached=cached,
        limits=f"At most {constants.MAX_COUNTRIES} countries per call.",
        licence=constants.LICENCE,
        notice=constants.NOTICE,
    )


async def get_years(
    measure: Measure, names: list[str] | None, start: int | None, end: int | None
) -> YearbookResult:
    names = countries.check(names)
    table = TABLES[measure]
    grid, when, cached = await load(table)
    if not all(re.fullmatch(r"\d{4}", c) for c in grid.columns):
        raise UpstreamError("The DHS table has columns that are not years.")
    years = [int(c) for c in grid.columns]
    chosen = [
        (y, i)
        for i, y in enumerate(years)
        if (start is None or y >= start) and (end is None or y <= end)
    ]
    if not chosen:
        raise InvalidInput(f"The table covers fiscal {min(years)} to {max(years)}.")
    chosen.sort(reverse=True)
    return YearbookResult(
        measure=measure,
        title=table.title,
        countries=[
            CountryYears(
                country=name,
                values=[
                    YearValue(fiscal_year=y, persons=grid.rows[name][i])
                    for y, i in chosen
                ],
            )
            for name in _choose(grid, names, chosen[0][1])
        ],
        note=note(measure),
        citation=_citation(table, when),
        provenance=_provenance(table, when, cached),
    )


async def get_classes(names: list[str] | None) -> ClassResult:
    names = countries.check(names)
    grid, when, cached = await load(CLASS_TABLE)
    if grid.columns[:1] != [TOTAL]:
        raise UpstreamError("The DHS table has an unexpected layout.")
    return ClassResult(
        fiscal_year=EDITION,
        title=CLASS_TABLE.title,
        countries=[
            CountryClasses(
                country=name,
                persons=dict(zip(grid.columns, grid.rows[name], strict=True)),
            )
            for name in _choose(grid, names, 0)
        ],
        note=note("permanent_residents"),
        citation=_citation(CLASS_TABLE, when),
        provenance=_provenance(CLASS_TABLE, when, cached),
    )
