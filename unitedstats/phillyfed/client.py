"""Payroll jobs as each jobs report gave them, from the Philadelphia Fed's file."""

import asyncio
from array import array
from datetime import UTC, datetime
from itertools import pairwise
from math import isnan, nan
from typing import NamedTuple

from unitedstats.core import cache
from unitedstats.core.errors import InvalidInput, NotFound
from unitedstats.core.http import get_file
from unitedstats.core.models import Provenance
from unitedstats.phillyfed import constants, files
from unitedstats.phillyfed.files import MONTH, check_as_of
from unitedstats.phillyfed.schemas import (
    MonthJobs,
    PublishedJobs,
    RevisionsResult,
)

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


def parse(content: bytes) -> Vintages:
    months, columns = files.parse(content, "EMPLOY")
    releases: dict[str, array[float]] = {}
    standing = {}
    current = ""
    for name, column in columns.items():
        # A column that repeats the one before is a month without a jobs report, such
        # as October 2025, when the government was shut down.
        if not current or column.tobytes() != releases[current].tobytes():
            current = name
            releases[name] = column
        standing[name] = current
    return Vintages(months, releases, standing)


async def load() -> tuple[Vintages, datetime, bool]:
    """The file, when it was read, and whether it came from the cache."""

    async def read() -> tuple[Vintages, datetime]:
        file = await get_file(constants.FILE)
        vintages = await asyncio.to_thread(parse, file.content)
        return vintages, file.retrieved_at

    (vintages, read_at), cached = await cache.load(
        constants.FILE, read, cache.KEEP_SECONDS
    )
    return vintages, read_at, cached


def provenance(
    read_at: datetime, cached: bool, url: str = constants.FILE
) -> Provenance:
    return Provenance(
        source="philadelphia-fed-real-time-data",
        url=url,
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
