"""Reads DHS's tables of refugees, asylum, removals and returns.

The yearbook prints them as web pages, by fiscal year. The key metrics are one workbook
of removals and returns by month, which also has the years after that yearbook.
"""

import asyncio
import io
import re
from datetime import datetime
from functools import partial
from typing import Any, NamedTuple
from urllib.parse import urljoin

from openpyxl import load_workbook

from unitedstats.core import cache
from unitedstats.core.errors import UpstreamError
from unitedstats.core.http import get_file, get_page
from unitedstats.core.shared import together
from unitedstats.dhs.constants import TOTAL, YEARBOOK_CACHE_SECONDS
from unitedstats.dhs.encounters import month_name
from unitedstats.dhs.yearbook import _Tables

SITE = "https://ohss.dhs.gov/"
TOPIC = f"{SITE}topics/immigration/"
# DHS renumbers its tables between editions, so these change together, by hand. The
# 2024 edition has no tables of removals and returns yet (read 2026-12-25).
PROTECTION_EDITION = 2024
REMOVALS_EDITION = 2023


class Table(NamedTuple):
    edition: int
    number: int
    title: str

    @property
    def url(self) -> str:
        return f"{TOPIC}yearbook/{self.edition}/table{self.number}"


# Column of a table by year -> kind of count.
Columns = dict[str, str]


class Group(NamedTuple):
    # The totals, for as many years as DHS has them.
    by_year: Table
    columns: Columns
    # Kind of count -> its table by nationality, for ten years.
    by_nationality: dict[str, Table]


REFUGEES = Group(
    Table(PROTECTION_EDITION, 13, "Refugee Arrivals"),
    {"Number": "refugee_arrivals"},
    {
        "refugee_arrivals": Table(
            PROTECTION_EDITION,
            14,
            "Refugee Arrivals by Region and Country of Nationality",
        )
    },
)
ASYLUM = Group(
    Table(
        PROTECTION_EDITION,
        16,
        "Individuals Granted Asylum Affirmatively or Defensively",
    ),
    {
        "Total": "asylum_grants",
        "Affirmative": "affirmative_asylum",
        "Defensive": "defensive_asylum",
    },
    {
        "affirmative_asylum": Table(
            PROTECTION_EDITION,
            17,
            "Individuals Granted Asylum Affirmatively by Region and Country of "
            "Nationality",
        ),
        "defensive_asylum": Table(
            PROTECTION_EDITION,
            19,
            "Individuals Granted Asylum Defensively by Region and Country of "
            "Nationality",
        ),
    },
)
REMOVALS = Group(
    Table(REMOVALS_EDITION, 39, "DHS Repatriations"),
    {
        "Removals": "removals",
        "Enforcement Returns": "enforcement_returns",
        "Administrative Returns": "administrative_returns",
        "Expulsions": "title_42_expulsions",
        "Total repatriations": "all_repatriations",
    },
    {
        "removals": Table(
            REMOVALS_EDITION,
            42,
            "DHS Removals by Known Criminal Status and Region and Country of "
            "Nationality",
        ),
        "enforcement_returns": Table(
            REMOVALS_EDITION,
            41,
            "DHS Enforcement Returns by Region and Country of Nationality",
        ),
        "administrative_returns": Table(
            REMOVALS_EDITION,
            40,
            "DHS Administrative Returns by Region and Country of Nationality",
        ),
    },
)

# DHS lists the workbooks of its key metrics here, with every nationality by month. On
# 2026-12-25 the newest was that of November 2024, as with the shorter "Immigration
# Enforcement and Legal Processes Monthly Tables", which have the same totals.
METRICS_PAGE = f"{SITE}khsm/dhs-repatriations"
METRICS_CACHE_SECONDS = 6 * 60 * 60
# The scripts use these patterns as well, in Python and in R (perl = TRUE), so they
# have no backslashes. Every workbook of the page has to match the second: one passed
# over in silence would leave the figures months behind.
LINK = '(?i)href="([^"]+[.]xlsx)"'
# "fy25m11" is November of fiscal 2025, which is November 2024.
NAME = "(?i)KHSM%20Repatriations%20fy([0-9]{2})m([0-9]{2})(?:_v?([0-9]+))?[.]xlsx"
TYPES: Columns = {
    "Removals": "removals",
    "Enforcement Returns": "enforcement_returns",
    "Administrative Returns": "administrative_returns",
    "Title 42 Expulsions": "title_42_expulsions",
}
# Each starts with "Annual" or "Monthly". One without types has every kind together, and
# one without citizenships has every nationality together.
SHEETS = ("Repatriations", "Repatriation Type", "Citizenship", "Type & Citp")
YEARS, COUNTRY, REGION = "Year", "Country of nationality", "Region of nationality"
NOT_COUNTRIES = (TOTAL, "Unknown", "All other countries", "Stateless")

# Kind of count -> nationality -> period ('FY2024' or '2024-11') -> count
Counts = dict[str, dict[str, dict[str, int | None]]]
# First heading of a table -> its rows, headings included.
Tables = dict[str, list[list[str]]]


class Metrics(NamedTuple):
    counts: Counts
    # Fiscal years that are not over in the workbook -> their months in it.
    unfinished: dict[str, str]


class Loaded(NamedTuple):
    counts: Counts
    regions: set[str]
    urls: list[str]
    retrieved_at: datetime
    cached: bool


def _number(text: str) -> int | None:
    """Null for X (does not apply), NA (not available) and D (withheld)."""
    digits = text.replace(",", "")
    return int(digits) if digits.isdecimal() else None


def _cell(text: str) -> str:
    """Without the mark of a footnote, as in 'Unknown[2]'."""
    return re.sub(r"\[\d+\]$", "", " ".join(text.split()))


def parse_page(content: bytes) -> Tables:
    """The first table of each kind on the page: by year, by country, by region."""
    parser = _Tables()
    parser.feed(content.decode("utf-8", "replace"))
    found: Tables = {}
    for table in parser.tables:
        rows = [[_cell(c) for c in row] for row in table if row]
        # The table of removals has two more by country after it, by criminal record.
        if rows and rows[0][0] in (YEARS, COUNTRY, REGION):
            found.setdefault(rows[0][0], rows)
    for name, rows in found.items():
        names = [row[0] for row in rows]
        if len({len(row) for row in rows}) > 1 or len(set(names)) < len(names):
            raise UpstreamError(f"DHS's table by {name.lower()} has unexpected rows.")
    return found


def totals(tables: Tables, columns: Columns) -> Counts:
    head, *rows = tables.get(YEARS, [[]])
    if not rows or not set(columns) <= set(head):
        raise UpstreamError("DHS's table by year has an unexpected layout.")
    if not all(re.fullmatch(r"\d{4}", row[0]) for row in rows):
        raise UpstreamError("DHS's table by year has rows that are not years.")
    return {
        kind: {TOTAL: {f"FY{r[0]}": _number(r[head.index(name)]) for r in rows}}
        for name, kind in columns.items()
    }


def nationalities(tables: Tables) -> tuple[dict[str, dict[str, int | None]], set[str]]:
    """The counts by country and region, and which of the names are regions."""
    if not {COUNTRY, REGION} <= set(tables):
        raise UpstreamError("DHS's table by nationality has an unexpected layout.")
    counts: dict[str, dict[str, int | None]] = {}
    for head, *rows in (tables[REGION], tables[COUNTRY]):
        if not all(re.fullmatch(r"\d{4}", year) for year in head[1:]):
            raise UpstreamError("DHS's table has columns that are not years.")
        for name, *values in rows:
            counts[name] = {
                f"FY{year}": _number(value)
                for year, value in zip(head[1:], values, strict=True)
            }
    regions = {row[0] for row in tables[REGION][1:]} - {TOTAL, "Unknown"}
    return counts, regions


def newest_workbook(page: str) -> str:
    found = []
    for link in re.findall(LINK, page):
        url = urljoin(METRICS_PAGE, link)
        name = re.fullmatch(NAME, url.rsplit("/", 1)[1])
        if name is None or not url.startswith(SITE):
            raise UpstreamError(f"DHS's workbook has an unexpected address: {url}")
        year, month, version = (int(part or 0) for part in name.groups())
        # October comes first in the fiscal year.
        found.append(((year, (month + 2) % 12, version), url))
    if not found:
        raise UpstreamError("DHS's page lists no workbook of repatriations.")
    return max(found)[1]


def _add_sheet(rows: list[tuple[Any, ...]], counts: Counts) -> None:
    head = [" ".join(str(cell).split()) for cell in rows[0]]
    year, quantity = head.index("Fiscal Year"), head.index("Quantity")
    month, kind, country = (
        head.index(name) if name in head else None
        for name in ("Month", "Repatriation Type", "Citizenship")
    )
    for row in rows[1:]:
        name = "all_repatriations" if kind is None else TYPES[row[kind]]
        # '01 October'
        period = (
            f"FY{row[year]}"
            if month is None
            else month_name(row[year], int(row[month][:2]) - 1)
        )
        nationality = TOTAL if country is None else row[country]
        found = counts.setdefault(name, {}).setdefault(nationality, {})
        if period in found:
            raise ValueError(f"{name} of {nationality} in {period} twice")
        found[period] = int(row[quantity])


def parse_workbook(content: bytes) -> Metrics:
    counts: Counts = {}
    try:
        book = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        for sheet in SHEETS:
            for span in ("Annual", "Monthly"):
                rows = book[f"{span} {sheet}"].iter_rows(values_only=True)
                _add_sheet(list(rows), counts)
        periods = counts["removals"][TOTAL]
        unfinished = {}
        for period in periods:
            if period.startswith("FY"):
                year = fiscal_year(period)
                mine = [p for p in periods if p[:2] != "FY" and fiscal_year(p) == year]
                if len(mine) < 12:
                    unfinished[period] = f"{min(mine)} to {max(mine)}"
    except Exception as exc:
        # openpyxl raises many kinds of error on a file it cannot read.
        raise UpstreamError(
            f"DHS's workbook of repatriations has an unexpected layout: {exc!r}"
        ) from exc
    return Metrics(counts, unfinished)


def fiscal_year(period: str) -> int:
    """2025 for 'FY2025' and for '2024-11'."""
    if period.startswith("FY"):
        return int(period[2:])
    return int(period[:4]) + (period[5:] >= "10")


async def load(group: Group) -> Loaded:
    """The yearbook's counts of a group."""

    async def page(url: str) -> tuple[tuple[Tables, datetime], bool]:
        async def read() -> tuple[Tables, datetime]:
            found = await get_page(url)
            return parse_page(found.content), found.retrieved_at

        return await cache.load(f"tables of {url}", read, YEARBOOK_CACHE_SECONDS)

    urls = [group.by_year.url, *(t.url for t in group.by_nationality.values())]
    pages = await together([partial(page, url) for url in urls])
    counts = totals(pages[0][0][0], group.columns)
    regions: set[str] = set()
    for kind, ((tables, _), _) in zip(group.by_nationality, pages[1:], strict=True):
        found, here = nationalities(tables)
        # The total comes from the table by year, which starts earlier.
        counts[kind] = found | counts[kind]
        regions |= here
    return Loaded(
        counts,
        regions,
        urls,
        min(when for (_, when), _ in pages),
        all(cached for _, cached in pages),
    )


async def load_metrics() -> tuple[Metrics, str]:
    async def find() -> str:
        page = await get_page(METRICS_PAGE)
        return newest_workbook(page.content.decode("utf-8", "replace"))

    url, _ = await cache.load(METRICS_PAGE, find, METRICS_CACHE_SECONDS)

    async def read() -> Metrics:
        file = await get_file(url)
        return await asyncio.to_thread(parse_workbook, file.content)

    metrics, _ = await cache.load(url, read, METRICS_CACHE_SECONDS)
    return metrics, url
