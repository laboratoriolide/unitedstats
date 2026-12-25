"""Reads the Philadelphia Fed's file of past payroll figures. It needs no key."""

import asyncio
import io
import re
import zipfile
from array import array
from datetime import UTC, datetime
from itertools import pairwise
from math import isnan, nan
from typing import NamedTuple

from openpyxl import load_workbook

from unitedstats.core import cache
from unitedstats.core.errors import InvalidInput, NotFound, UpstreamError
from unitedstats.core.http import get_file
from unitedstats.core.models import Provenance
from unitedstats.phillyfed import constants
from unitedstats.phillyfed.schemas import (
    MonthJobs,
    PublishedJobs,
    RevisionsResult,
)

MONTH = re.compile(r"(?:19|20)\d\d-(?:0[1-9]|1[0-2])")
HEADING = re.compile(r"EMPLOY(\d\d)M(\d{1,2})")
ROW = re.compile(r"(\d{4}):(\d\d)")
MISSING = "#N/A"
# The file's notes (specific_documentation_employ.pdf, read 2026-12-25) say that these
# lack the revision BLS published on June 30, 2003.
INCOMPLETE = ("2003-07", "2003-08", "2003-09", "2003-10")


class Vintages(NamedTuple):
    months: tuple[str, ...]
    # Release -> jobs in each of `months`, NaN where it has none. A month in which BLS
    # published nothing new is not here.
    releases: dict[str, array[float]]
    # Every month the file has a column for -> the release that was current then.
    standing: dict[str, str]


class Version(NamedTuple):
    release: str
    number: int
    level: float
    change: float | None


def shift(month: str, steps: int) -> str:
    count = int(month[:4]) * 12 + int(month[5:]) - 1 + steps
    return f"{count // 12}-{count % 12 + 1:02d}"


def _without_properties(content: bytes) -> io.BytesIO:
    """The workbook without its title and dates.

    The file writes them in a form that openpyxl refuses, and then it reads nothing.
    """
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(content)) as old, zipfile.ZipFile(out, "w") as new:
        for name in old.namelist():
            if name != "docProps/core.xml":
                new.writestr(name, old.read(name))
    out.seek(0)
    return out


def _release(heading: object) -> str:
    match = HEADING.fullmatch(str(heading))
    if match is None:
        raise ValueError(f"unknown column {heading!r}")
    year = int(match[1])
    # The first column is December 1964.
    return f"{1900 + year if year >= 64 else 2000 + year}-{int(match[2]):02d}"


def _month(text: object) -> str:
    match = ROW.fullmatch(str(text))
    if match is None:
        raise ValueError(f"unknown row {text!r}")
    return f"{match[1]}-{match[2]}"


def _jobs(value: object) -> float:
    if value is None or value == MISSING:
        return nan
    if isinstance(value, int | float):
        return float(value)
    raise ValueError(f"unknown value {value!r}")


def parse(content: bytes) -> Vintages:
    try:
        book = load_workbook(
            _without_properties(content), read_only=True, data_only=True
        )
        rows = book.worksheets[0].iter_rows(values_only=True)
        columns = [_release(heading) for heading in next(rows)[1:] if heading]
        values = [array("d") for _ in columns]
        months = []
        for row in rows:
            if row[0] is None:
                continue
            months.append(_month(row[0]))
            cells = row[1 : len(columns) + 1]
            for column, value in zip(values, cells, strict=True):
                column.append(_jobs(value))
        for name, sequence in (("columns", columns), ("rows", months)):
            if not sequence or any(shift(a, 1) != b for a, b in pairwise(sequence)):
                raise ValueError(f"the {name} skip a month")
    except Exception as exc:
        # openpyxl raises many kinds of error on a file it cannot read.
        raise UpstreamError(
            f"The Philadelphia Fed's payroll file has an unexpected layout: {exc!r}"
        ) from exc
    releases: dict[str, array[float]] = {}
    standing = {}
    current = ""
    for name, column in zip(columns, values, strict=True):
        # A column that repeats the one before is a month without a jobs report, such
        # as October 2025, when the government was shut down.
        if not current or column.tobytes() != releases[current].tobytes():
            current = name
            releases[name] = column
        standing[name] = current
    return Vintages(tuple(months), releases, standing)


async def load() -> tuple[Vintages, datetime, bool]:
    """The file, when it was read, and whether it came from the cache."""
    hit: tuple[Vintages, datetime] | None = cache.get(constants.FILE)
    if hit is not None:
        return *hit, True
    file = await get_file(constants.FILE)
    vintages = await asyncio.to_thread(parse, file.content)
    cache.put(constants.FILE, (vintages, file.retrieved_at), constants.CACHE_SECONDS)
    return vintages, file.retrieved_at, False


def provenance(read_at: datetime, cached: bool) -> Provenance:
    return Provenance(
        source="philadelphia-fed-real-time-data",
        url=constants.FILE,
        queried_at=read_at,
        cached=cached,
        licence=constants.LICENCE,
        notice=constants.NOTICE,
    )


def versions(vintages: Vintages, month: str) -> list[Version]:
    """The month in every report that has it, oldest first."""
    if month not in vintages.months:
        return []
    row = vintages.months.index(month)
    found: list[Version] = []
    for release, column in vintages.releases.items():
        level = column[row]
        if isnan(level):
            continue
        before = column[row - 1] if row else nan
        change = None if isnan(before) else level - before
        found.append(Version(release, len(found) + 1, level, change))
    return found


def standing_release(vintages: Vintages, as_of: str) -> str:
    """The release that was current at the end of a month."""
    names = list(vintages.standing)
    if as_of < names[0]:
        raise NotFound(f"The file of past figures starts in {names[0]}.")
    if as_of > names[-1]:
        raise NotFound(
            f"The file of past figures ends with the report of {names[-1]}. The "
            "Philadelphia Fed adds each report at the end of its month. For a newer "
            "one, use bls_get_series if it is the current one, or us_get_vintage."
        )
    return vintages.standing[as_of]


def _published(version: Version) -> PublishedJobs:
    return PublishedJobs(
        release=version.release,
        release_number=version.number,
        change=None if version.change is None else round(version.change),
        level=round(version.level),
    )


def _choose(found: list[Version], every: bool) -> list[Version]:
    if every:
        # The first, and then each one that differs from the one before.
        return found[:1] + [
            new
            for old, new in pairwise(found)
            if (old.level, old.change) != (new.level, new.change)
        ]
    return found[:3] + found[3:][-1:]


def check_months(months: list[str] | None) -> list[str]:
    wanted = sorted(set(months or []))
    if len(wanted) > constants.MAX_MONTHS:
        raise InvalidInput(f"Give at most {constants.MAX_MONTHS} months.")
    for month in wanted:
        if not MONTH.fullmatch(month):
            raise InvalidInput(f"Write months as 2026-09, not {month!r}.")
    return wanted


def check_as_of(as_of: str | None) -> None:
    if as_of is not None and not MONTH.fullmatch(as_of):
        raise InvalidInput(
            f"as_of is the month of a jobs report, such as 2026-11, not {as_of!r}. The "
            "file does not have the day."
        )


async def get_revisions(
    months: list[str] | None, as_of: str | None, every_version: bool
) -> RevisionsResult:
    wanted = check_months(months)
    check_as_of(as_of)
    if as_of and every_version:
        raise InvalidInput("Give as_of or every_version, not both.")
    vintages, read_at, cached = await load()
    newest = next(reversed(vintages.releases))
    warnings = []
    release = None
    if as_of:
        release = standing_release(vintages, as_of)
        if release != as_of:
            warnings.append(
                f"BLS published no jobs report in {as_of}. These are the figures of "
                f"{release}, which still stood."
            )
    if not wanted:
        column = vintages.releases[release or newest]
        published = [
            month
            for month, level in zip(vintages.months, column, strict=True)
            if not isnan(level)
        ]
        wanted = published[-constants.DEFAULT_MONTHS :]

    found = []
    for month in wanted:
        chosen = versions(vintages, month)
        if release:
            chosen = [v for v in chosen if v.release == release]
        else:
            chosen = _choose(chosen, every_version)
        if not chosen:
            warnings.append(
                f"No figure for {month} "
                + (f"in the report of {release}." if release else "in the file.")
            )
            continue
        first, last = chosen[0].change, chosen[-1].change
        found.append(
            MonthJobs(
                month=month,
                versions=[_published(version) for version in chosen],
                revision=None
                if len(chosen) == 1 or first is None or last is None
                else round(last - first),
            )
        )
    if not found:
        raise NotFound(
            " ".join(warnings)
            + f" The file covers {vintages.months[0]} to {last_month(vintages)}, in "
            f"reports from {next(iter(vintages.releases))} to {newest}."
        )
    used = {v.release for month in found for v in month.versions}
    if used & set(INCOMPLETE):
        warnings.append(
            "The reports of July to October 2003 in this file lack the revision BLS "
            "published on June 30, 2003."
        )
    if release is None:
        warnings.append(
            f"The file ends with the report of {newest}. BLS may have revised these "
            f"months since: bls_get_series with {constants.SERIES_ID} has the current "
            "figure."
        )
    when = f"as published in {release}" if release else "as published in each report"
    return RevisionsResult(
        title=constants.TITLE,
        units=constants.UNITS,
        seasonally_adjusted=True,
        newest_release=newest,
        months=found,
        citation=(
            f"U.S. Bureau of Labor Statistics, {constants.TITLE.lower()}, seasonally "
            f"adjusted, {when}, from the Real-Time Data Set for Macroeconomists of the "
            f"Federal Reserve Bank of Philadelphia, {constants.PAGE}, retrieved "
            f"{read_at.astimezone(UTC):%Y-%m-%d}."
        ),
        warnings=warnings,
        provenance=provenance(read_at, cached),
    )


def last_month(vintages: Vintages) -> str:
    """The last month with a figure."""
    newest = next(reversed(vintages.releases.values()))
    return max(
        month
        for month, level in zip(vintages.months, newest, strict=True)
        if not isnan(level)
    )
