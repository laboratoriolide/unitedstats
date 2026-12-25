"""Reads CBP's monthly files of encounters by citizenship."""

import asyncio
import csv
import io
import re
from collections import Counter
from datetime import datetime
from typing import Literal, NamedTuple
from urllib.parse import urljoin

from unitedstats.core import cache
from unitedstats.core.errors import InvalidInput, UpstreamError
from unitedstats.core.http import get_file, get_page
from unitedstats.core.models import Provenance
from unitedstats.dhs import constants, countries
from unitedstats.dhs.constants import BORDERS, MONTHS, TOTAL, Border
from unitedstats.dhs.schemas import (
    CitizenshipEncounters,
    EncounterCount,
    EncountersResult,
)

Frequency = Literal["fiscal_year", "month"]
# The scripts use these two patterns as well, in Python and in R (perl = TRUE), so they
# have no backslashes, which R would read as escapes.
#
# Every link that looks like a file by area of responsibility, understood or not: one
# passed over in silence would leave the figures months behind.
LINK = '(?i)href="([^"]*nationwide-encounters[^"/]*aor[^"/]*[.]csv[^"/]*)"'
# The site adds _0, _1... to a file whose name is already taken.
NAME = (
    "(?i)nationwide-encounters-fy([0-9][0-9])-fy([0-9][0-9])"
    "(?:-(oct(?:ober)?|nov(?:ember)?|dec(?:ember)?|jan(?:uary)?|feb(?:ruary)?"
    "|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:tember)?))?"
    "-aor(?:_([0-9]+))?[.]csv"
)
TYPES = ("Apprehensions", "Inadmissibles", "Expulsions")
NOTE = (
    "Encounters are events, not people: someone stopped twice counts twice. They do "
    "not measure entries or people who were not stopped. Citizenship is not country "
    "of birth. CBP names 21 citizenships and puts the rest in OTHER. Fiscal years run "
    "from October 1 to September 30. CBP can revise any month until it closes the "
    "fiscal year, and sometimes later."
)


class File(NamedTuple):
    url: str
    first_year: int
    last_year: int


class Key(NamedTuple):
    fiscal_year: int
    month: int  # 0 is October
    citizenship: str
    border: str
    type: str


Counts = Counter[Key]


def links(page: str) -> list[File]:
    """The files programs may read, newest first."""
    found = {}
    for link in re.findall(LINK, page):
        url = urljoin(constants.ENCOUNTERS_PAGE, link)
        if constants.CLOSED_FOLDER in url:
            continue
        name = re.fullmatch(NAME, url.rsplit("/", 1)[1])
        if name is None or not url.startswith(constants.CBP):
            raise UpstreamError(f"CBP's file has an unexpected name or address: {url}")
        first, last, month, suffix = name.groups()
        # A name without a month is a complete fiscal year. Addresses start with the
        # month of publication, so the last one is the newest of two equal names.
        order = (
            int(last),
            MONTHS.index((month or "sep")[:3].upper()),
            int(suffix or -1),
            url,
        )
        found[File(url, 2000 + int(first), 2000 + int(last))] = order
    if not found:
        raise UpstreamError("CBP's page lists no encounter files.")
    return sorted(found, key=lambda f: found[f], reverse=True)


def parse(content: bytes) -> Counts:
    counts: Counts = Counter()
    try:
        for row in csv.DictReader(io.StringIO(content.decode("utf-8-sig"))):
            if row["Encounter Type"] not in TYPES:
                raise UpstreamError(f"New encounter type: {row['Encounter Type']!r}.")
            if row["Land Border Region"] not in BORDERS.values():
                raise UpstreamError(f"New border: {row['Land Border Region']!r}.")
            key = Key(
                int(row["Fiscal Year"][:4]),
                MONTHS.index(row["Month (abbv)"].upper()),
                row["Citizenship"].strip(),
                row["Land Border Region"],
                row["Encounter Type"],
            )
            counts[key] += int(row["Encounter Count"].replace(",", ""))
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        raise UpstreamError("The CBP file has an unexpected layout.") from exc
    if not counts:
        raise UpstreamError("The CBP file is empty.")
    return counts


async def _files() -> tuple[list[File], datetime, bool]:
    hit = cache.get(constants.ENCOUNTERS_PAGE)
    if hit is not None:
        files, when = hit
        return files, when, True
    page = await get_page(constants.ENCOUNTERS_PAGE)
    files = links(page.content.decode("utf-8", "replace"))
    cache.put(
        constants.ENCOUNTERS_PAGE,
        (files, page.retrieved_at),
        constants.ENCOUNTERS_CACHE_SECONDS,
    )
    return files, page.retrieved_at, False


async def _counts(url: str) -> Counts:
    hit = cache.get(url)
    if hit is None:
        download = await get_file(url)
        # The file is large; keep the server free while it is read.
        hit = await asyncio.to_thread(parse, download.content)
        cache.put(url, hit, constants.ENCOUNTERS_CACHE_SECONDS)
    return hit


async def first_year() -> int:
    """The first fiscal year in the files that programs may read."""
    files, *_ = await _files()
    return min(f.first_year for f in files)


async def load(start: int | None) -> tuple[Counts, list[str], datetime, bool]:
    """Each fiscal year from the newest file that has it."""
    files, when, cached = await _files()
    earliest = min(f.first_year for f in files)
    start = files[0].first_year if start is None else start
    if not earliest <= start <= files[0].last_year:
        raise InvalidInput(
            f"start_fiscal_year goes from {earliest} to {files[0].last_year}."
        )
    counts: Counts = Counter()
    used, oldest = [], files[0].last_year + 1
    for file in files:
        if file.first_year >= oldest:
            continue
        for key, count in (await _counts(file.url)).items():
            if start <= key.fiscal_year < oldest:
                counts[key] += count
        used.append(file.url)
        oldest = file.first_year
        if oldest <= start:
            break
    missing = set(range(start, files[0].last_year + 1)) - {
        k.fiscal_year for k in counts
    }
    if missing:
        raise UpstreamError(f"CBP's files have no data for fiscal {sorted(missing)}.")
    return counts, used, when, cached


def month_name(year: int, month: int) -> str:
    """('2027', 1) -> '2026-11'."""
    return f"{year - 1}-{month + 10}" if month < 3 else f"{year}-{month - 2:02}"


def _observation(
    period: str, counts: Counter[tuple[int, int, str]], keys: list[tuple[int, int]]
) -> EncounterCount:
    by_type = {t: sum(counts[y, m, t] for y, m in keys) for t in TYPES}
    return EncounterCount(
        period=period,
        encounters=sum(by_type.values()),
        apprehensions=by_type["Apprehensions"],
        inadmissibles=by_type["Inadmissibles"],
        expulsions=by_type["Expulsions"],
    )


async def get_encounters(
    names: list[str] | None, border: Border, frequency: Frequency, start: int | None
) -> EncountersResult:
    names = countries.check(names)
    everything, used, when, cached = await load(start)
    # Taken before the filters, so a month with no encounters shows as 0.
    months = sorted({(k.fiscal_year, k.month) for k in everything}, reverse=True)
    printed = sorted({k.citizenship for k in everything})
    by_name: dict[str, Counter[tuple[int, int, str]]] = {
        n: Counter() for n in (TOTAL, *printed)
    }
    for key, count in everything.items():
        if border == "all" or key.border == BORDERS[border]:
            for name in (TOTAL, key.citizenship):
                by_name[name][key.fiscal_year, key.month, key.type] += count
    if names is None:
        ranked = sorted(
            (n for n in printed if n != "OTHER"), key=lambda n: -by_name[n].total()
        )
        chosen = [TOTAL, *ranked[: constants.TOP]]
    else:
        hint = f" CBP names only these: {', '.join(printed)}."
        chosen = list(dict.fromkeys(countries.find(n, by_name, hint) for n in names))

    results = []
    for name in chosen:
        counts = by_name[name]
        observations = []
        if frequency == "month":
            observations = [
                _observation(month_name(*key), counts, [key]) for key in months
            ]
        else:
            for year in sorted({y for y, _ in months}, reverse=True):
                keys = [key for key in months if key[0] == year]
                found = _observation(f"FY{year}", counts, keys)
                if len(keys) < 12:
                    found.months = f"{month_name(*keys[-1])} to {month_name(*keys[0])}"
                    before = [(year - 1, m) for _, m in keys]
                    if set(before) <= set(months):
                        found.same_months_year_earlier = _observation(
                            "", counts, before
                        ).encounters
                observations.append(found)
        results.append(
            CitizenshipEncounters(citizenship=name, observations=observations)
        )
    latest = month_name(*months[0])
    return EncountersResult(
        border=border,
        latest_month=latest,
        citizenships=results,
        note=NOTE,
        files=used,
        citation=(
            f"Source: U.S. Customs and Border Protection, Nationwide Encounters, "
            f"{BORDERS[border] if border != 'other' else 'outside the land borders'}, "
            f"data through {latest}, {constants.ENCOUNTERS_PAGE}, retrieved "
            f"{when:%Y-%m-%d}."
        ),
        provenance=Provenance(
            source="cbp-nationwide-encounters",
            url=constants.ENCOUNTERS_PAGE,
            queried_at=when,
            cached=cached,
            limits=f"At most {constants.MAX_COUNTRIES} citizenships per call.",
            licence=constants.LICENCE,
            notice=constants.NOTICE,
        ),
    )
