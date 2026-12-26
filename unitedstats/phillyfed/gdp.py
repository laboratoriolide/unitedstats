"""Real GDP growth as BEA first estimated it and as it was revised."""

import asyncio
import re
from array import array
from datetime import UTC, datetime
from itertools import pairwise
from math import isnan
from typing import Literal, NamedTuple

from unitedstats.core import cache
from unitedstats.core.errors import InvalidInput, NotFound
from unitedstats.core.http import get_file
from unitedstats.phillyfed import constants, files
from unitedstats.phillyfed.client import provenance
from unitedstats.phillyfed.files import Table, check_as_of, shift
from unitedstats.phillyfed.schemas import (
    GrowthResult,
    PublishedGrowth,
    QuarterGrowth,
)

QUARTER = re.compile(r"(?:19|20)\d\d-Q[1-4]")
ESTIMATES: tuple[Literal["first", "second", "third"], ...] = (
    "first",
    "second",
    "third",
)


ROUNDING = (
    "Growth is computed from levels with one decimal, so next to a rounding boundary "
    "BEA's own figure can be 0.1 away."
)


class Version(NamedTuple):
    vintage: str
    level: float
    growth: float | None
    estimate: Literal["first", "second", "third"] | None


async def load() -> tuple[Table, datetime, bool]:
    """The file, when it was read, and whether it came from the cache."""

    async def read() -> tuple[Table, datetime]:
        file = await get_file(constants.GDP_FILE)
        table = await asyncio.to_thread(files.parse, file.content, "ROUTPUT")
        return table, file.retrieved_at

    (table, read_at), cached = await cache.load(
        constants.GDP_FILE, read, cache.KEEP_SECONDS
    )
    return table, read_at, cached


def measure(vintage: str) -> str:
    return "GDP" if vintage >= constants.GDP_SINCE else "GNP"


def _unrounded(column: array[float], row: int) -> float | None:
    if row == 0 or isnan(column[row]) or isnan(column[row - 1]):
        return None
    return ((column[row] / column[row - 1]) ** 4 - 1) * 100


def growth(column: array[float], row: int) -> float | None:
    """At an annual rate, with one decimal, like BEA's."""
    exact = _unrounded(column, row)
    return None if exact is None else round(exact, 1)


def or_rounded(column: array[float], row: int) -> float | None:
    """The other figure that BEA can have published, if there is one.

    The file has levels with one decimal, and BEA computes growth from more. For the
    second estimate of 2024-Q1 the levels give 1.249, and BEA published 1.3.
    """
    exact = _unrounded(column, row)
    if exact is None:
        return None
    # Half of the last digit in both levels, and as much again in BEA's own index.
    slack = 400 * 0.1 / column[row] + 0.005
    near = {round(exact - slack, 1), round(exact + slack, 1)} - {round(exact, 1)}
    return near.pop() if near else None


def advance_vintage(quarter: str) -> str:
    """The first vintage with a quarter that BEA publishes on time.

    The advance estimate comes out at the end of the month after the quarter, so it is
    in the file from the middle of the next one.
    """
    return shift(f"{quarter[:4]}-{int(quarter[-1]) * 3:02d}", 2)


def versions(table: Table, quarter: str) -> list[Version]:
    """The quarter in every vintage that has it, oldest first."""
    if quarter not in table.periods:
        return []
    row = table.periods.index(quarter)
    has = [name for name, column in table.vintages.items() if not isnan(column[row])]
    regular = dict(
        zip([shift(advance_vintage(quarter), n) for n in range(3)], ESTIMATES)
    )
    on_time = bool(has) and has[0] == advance_vintage(quarter)
    return [
        Version(
            name,
            table.vintages[name][row],
            growth(table.vintages[name], row),
            regular.get(name) if on_time else None,
        )
        for name in has
    ]


def vintage(table: Table, as_of: str) -> array[float]:
    names = list(table.vintages)
    if as_of < names[0]:
        raise NotFound(f"The file of past GDP estimates starts in {names[0]}.")
    if as_of > names[-1]:
        raise NotFound(
            f"The file of past GDP estimates ends in the middle of {names[-1]}. The "
            "Philadelphia Fed adds each month at its end. For a newer estimate see "
            "https://www.bea.gov/data/gdp/gross-domestic-product."
        )
    return table.vintages[as_of]


def _choose(found: list[Version], every: bool) -> list[Version]:
    if every:
        # The first, and then each one whose growth differs from the one before.
        return found[:1] + [
            new for old, new in pairwise(found) if old.growth != new.growth
        ]
    return found[:3] + found[3:][-1:]


def check_quarters(quarters: list[str] | None) -> list[str]:
    wanted = sorted(set(quarters or []))
    if len(wanted) > constants.MAX_QUARTERS:
        raise InvalidInput(f"Give at most {constants.MAX_QUARTERS} quarters.")
    for quarter in wanted:
        if not QUARTER.fullmatch(quarter):
            raise InvalidInput(f"Write quarters as 2026-Q3, not {quarter!r}.")
    return wanted


async def get_growth(
    quarters: list[str] | None, as_of: str | None, every_version: bool
) -> GrowthResult:
    wanted = check_quarters(quarters)
    check_as_of(as_of)
    if as_of and every_version:
        raise InvalidInput("Give as_of or every_version, not both.")
    table, read_at, cached = await load()
    newest = next(reversed(table.vintages))
    column = vintage(table, as_of or newest)
    published = [
        quarter
        for quarter, level in zip(table.periods, column, strict=True)
        if not isnan(level)
    ]
    wanted = wanted or published[-constants.DEFAULT_QUARTERS :]

    found, warnings = [], []
    for quarter in wanted:
        every = versions(table, quarter)
        if as_of:
            chosen = [v for v in every if v.vintage == as_of]
        else:
            chosen = _choose(every, every_version)
        if not chosen:
            warnings.append(
                f"No figure for {quarter} "
                + (f"in the middle of {as_of}." if as_of else "in the file.")
            )
            continue
        if every[0].vintage > advance_vintage(quarter) and every[0].vintage != next(
            iter(table.vintages)
        ):
            warnings.append(
                f"{quarter} is first in the file in {every[0].vintage}, later than "
                "usual, as after a government shutdown. Its versions are what stood in "
                "the middle of each month, and not the usual three estimates."
            )
        first, last = chosen[0].growth, chosen[-1].growth
        found.append(
            QuarterGrowth(
                quarter=quarter,
                versions=[
                    PublishedGrowth(
                        vintage=v.vintage,
                        estimate=v.estimate,
                        growth=v.growth,
                        level=round(v.level, 1),
                    )
                    for v in chosen
                ],
                revision=None
                if len(chosen) == 1 or first is None or last is None
                else round(last - first, 1),
            )
        )
    if not found:
        raise NotFound(
            " ".join(warnings)
            + f" The file covers {table.periods[0]} to {published[-1]}, as they stood "
            f"from {next(iter(table.vintages))} to {newest}."
        )
    used = [v.vintage for quarter in found for v in quarter.versions]
    if min(used) < constants.GDP_SINCE:
        warnings.append(
            "Before December 1991 BEA's headline measure was gross national product "
            "(GNP), so the versions until then are growth of real GNP."
        )
    if as_of is None:
        warnings.append(
            f"The file ends in the middle of {newest}. BEA may have published a newer "
            "estimate since, which this server does not have. Do not call these figures "
            "current: name the estimate or the month of each."
        )
    edges = [
        f"{quarter.quarter} in {v.vintage} ({v.growth} or {other})"
        for quarter in found
        for v in quarter.versions
        if (
            other := or_rounded(
                table.vintages[v.vintage], table.periods.index(quarter.quarter)
            )
        )
        is not None
    ]
    if edges:
        warnings.append(f"{ROUNDING} Here: {', '.join(edges)}.")
    names = {measure(name) for name in used}
    title = f"Growth of real {' and '.join(sorted(names))}"
    when = f"as it stood in the middle of {as_of}" if as_of else "past estimates"
    return GrowthResult(
        title=title,
        units=constants.GDP_UNITS,
        seasonally_adjusted=True,
        newest_vintage=newest,
        quarters=found,
        citation=(
            f"U.S. Bureau of Economic Analysis, {title[0].lower()}{title[1:]}, {when}, "
            "computed from the Real-Time Data Set for Macroeconomists of the Federal "
            f"Reserve Bank of Philadelphia, {constants.GDP_PAGE}, retrieved "
            f"{read_at.astimezone(UTC):%Y-%m-%d}."
        ),
        warnings=warnings,
        provenance=provenance(read_at, cached, constants.GDP_FILE),
    )
