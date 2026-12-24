"""Downloads the yearly files, finds the newest, and keeps them parsed for a while."""

import asyncio
import csv
import io
from collections.abc import Callable
from datetime import UTC, datetime
from typing import NamedTuple

from unitedstats.core import cache
from unitedstats.core.errors import InvalidInput, NotFound, UpstreamError
from unitedstats.core.http import get_file
from unitedstats.core.models import Provenance
from unitedstats.irs import constants
from unitedstats.irs.constants import FIPS_TO_POSTAL, STATES
from unitedstats.irs.schemas import Flow

# Downloads at the same time.
PARALLEL = 4


class Loaded[T](NamedTuple):
    value: T
    url: str
    retrieved_at: datetime
    cached: bool

    def provenance(self, source: str) -> Provenance:
        return Provenance(
            source=source,
            url=self.url,
            queried_at=self.retrieved_at,
            cached=self.cached,
            licence=constants.LICENCE,
        )


async def load[T](url: str, parse: Callable[[bytes], T]) -> Loaded[T]:
    hit = cache.get(url)
    if hit is not None:
        value, when = hit
        return Loaded(value, url, when, True)
    download = await get_file(url)
    try:
        value = parse(download.content)
    except (LookupError, TypeError, ValueError) as exc:
        raise UpstreamError(f"{url} is not laid out as expected: {exc}") from exc
    cache.put(url, (value, download.retrieved_at), constants.CACHE_SECONDS)
    return Loaded(value, url, download.retrieved_at, False)


async def load_all[T](urls: list[str], parse: Callable[[bytes], T]) -> list[Loaded[T]]:
    gate = asyncio.Semaphore(PARALLEL)

    async def one(url: str) -> Loaded[T]:
        async with gate:
            return await load(url, parse)

    return list(await asyncio.gather(*map(one, urls)))


async def newest[T](
    known: int, urls: Callable[[int], list[str]], parse: Callable[[bytes], T]
) -> int:
    """The last year with every file published. The next one is tried by address."""
    key = f"irs-newest|{urls(known)[0]}"
    found: int | None = cache.get(key)
    if found is None:
        found = known
        while found < datetime.now(UTC).year:
            try:
                await load_all(urls(found + 1), parse)
            except NotFound:
                break
            found += 1
        cache.put(key, found, constants.CACHE_SECONDS)
    return found


def check_years(years: list[int] | None, first: int, last: int, what: str) -> list[int]:
    """Newest first. None stands for the newest year."""
    asked = sorted(set(years or [last]), reverse=True)
    outside = [str(year) for year in asked if not first <= year <= last]
    if outside:
        raise InvalidInput(
            f"{what} here goes from {first} to {last}, not {', '.join(outside)}."
        )
    return asked


def read_states(names: list[str], known: dict[str, str]) -> tuple[list[str], bool]:
    """Postal codes, and whether "all states" was asked for."""
    codes: list[str] = []
    everything = False
    by_name = {name.casefold(): code for code, name in known.items()}
    by_name |= {"usa": "US", "other areas": "OA"} if "US" in known else {}
    for name in names:
        key = " ".join(name.split()).casefold()
        if key == "all states":
            everything = True
            codes += STATES
        elif key.upper() in known:
            codes.append(key.upper())
        elif key in by_name:
            codes.append(by_name[key])
        else:
            raise InvalidInput(
                f"{name!r} is not a state here. Write TX, Texas or 'all states'. "
                "There are no counties, cities or ZIP codes."
            )
    if not codes:
        raise InvalidInput("Give at least one state, or 'all states'.")
    return list(dict.fromkeys(codes)), everything


# (state, income class) -> column -> value
Income = dict[tuple[str, int], dict[str, int]]
INCOME_COLUMNS = {
    "N1",
    "N2",
    *(column for item in constants.ITEMS.values() for column in item[1:]),
}


def _rows(content: bytes) -> list[dict[str, str]]:
    reader = csv.reader(io.StringIO(content.decode("utf-8-sig")))
    # The case of the headings changes from year to year.
    heading = [name.strip().upper() for name in next(reader, [])]
    return [dict(zip(heading, row, strict=True)) for row in reader if row]


def parse_income(content: bytes) -> Income:
    income: Income = {}
    for row in _rows(content):
        key = row["STATE"].strip().upper(), int(row["AGI_STUB"])
        if key in income:
            raise ValueError(f"{key} is there twice")
        income[key] = {
            name: int(value.replace(",", ""))
            for name, value in row.items()
            if name in INCOME_COLUMNS
        }
    if any((state, constants.ALL_CLASSES) not in income for state in ("US", *STATES)):
        raise ValueError("a state is missing")
    if not {"N1", "N2", "A00100"} <= income["US", constants.ALL_CLASSES].keys():
        raise ValueError("the columns of returns, people or AGI are missing")
    return income


ABROAD, OTHER_STATES, SAME_STATE = "abroad", "other states", "same state"


# state -> the other state, or one of the three groups above -> flow. The state
# itself stands for those who did not move. None is a flow the IRS withholds.
Migration = dict[str, dict[str, Flow | None]]


def parse_migration(content: bytes) -> Migration:
    migration: Migration = {}
    for row in _rows(content):
        # The state the file is about comes first, then the other one.
        about, other_code, _, label, *_ = row.values()
        state = FIPS_TO_POSTAL[about.zfill(2)]
        code = other_code.zfill(2)
        if code in ("57", "72", "96"):
            # 57 repeats 98, and 96 is the sum of 97 and 98. 72 is Puerto Rico: it
            # is part of 98, and only one stray row of 2011-2012 names it.
            continue
        if code == "97":
            # Two different totals share this code. Only the label tells them apart.
            other = SAME_STATE if "same state" in label.lower() else OTHER_STATES
        else:
            other = ABROAD if code == "98" else FIPS_TO_POSTAL[code]
        flows = migration.setdefault(state, {})
        if other in flows:
            raise ValueError(f"{state} has {other} twice")
        returns, people, agi = (int(row[name]) for name in ("N1", "N2", "AGI"))
        # -1 marks a withheld flow. In AGI alone it would be a real loss.
        flows[other] = (
            None if returns == -1 else Flow(returns=returns, people=people, agi=agi)
        )
    for code in STATES:
        if not all(migration.get(code, {}).get(key) for key in (OTHER_STATES, code)):
            raise ValueError(f"the totals of {code} are missing")
    return migration
