"""Finds NCUA's quarterly files on their page, downloads them and reads them."""

import asyncio
import csv
import io
import re
import zipfile
from datetime import datetime
from typing import NamedTuple

from unitedstats.core import cache
from unitedstats.core.errors import UpstreamError
from unitedstats.core.http import get_file, get_page
from unitedstats.core.models import Provenance
from unitedstats.core.shared import together
from unitedstats.ncua import constants
from unitedstats.ncua.constants import ACCOUNTS, KINDS, PAGE


class CreditUnion(NamedTuple):
    charter: int
    name: str
    other_names: tuple[str, ...]
    city: str
    # The code of the state NCUA counts it in.
    state: str
    kind: str
    # Dollars, but for the members.
    members: int | None
    assets: int | None
    shares_and_deposits: int | None
    loans: int | None
    net_income_year_to_date: int | None


class Quarter(NamedTuple):
    quarter: str
    credit_unions: tuple[CreditUnion, ...]
    url: str
    retrieved_at: datetime
    cached: bool


async def links() -> dict[str, str]:
    """Quarter -> the address of its file."""

    async def read() -> dict[str, str]:
        page = (await get_page(PAGE)).content.decode("utf-8", "replace")
        found = {}
        for path in re.findall(constants.LINK, page, re.IGNORECASE):
            day = re.sub(r"5300Data|\D", "", path.rsplit("/", 1)[1])
            # The file of June 2013 has the month first, and two digits of the year.
            day = day if len(day) == 6 else f"20{day[2:]}{day[:2]}"
            quarter = f"{day[:4]}-Q{int(day[4:]) // 3}"
            if quarter >= constants.FIRST_QUARTER:
                found[quarter] = constants.SITE + path
        if not found:
            raise UpstreamError(f"{PAGE} no longer links to the files this tool reads.")
        return found

    return (await cache.load(PAGE, read, constants.PAGE_SECONDS))[0]


def _table(archive: zipfile.ZipFile, name: str, columns: list[str]) -> list[list[str]]:
    """The columns asked for, of each row. The case of all names varies by quarter."""
    member = next(n for n in archive.namelist() if n.lower() == name)
    with archive.open(member) as file:
        rows = csv.reader(io.TextIOWrapper(file, "cp1252", "replace", newline=""))
        header = [column.upper() for column in next(rows)]
        at = [header.index(column) for column in columns]
        return [[row[i].strip() for i in at] for row in rows]


def _read(archive: zipfile.ZipFile, quarter: str) -> list[CreditUnion]:
    amounts: dict[str, dict[str, int | None]] = {}
    for file, accounts in ACCOUNTS.items():
        for charter, *values in _table(
            archive, file, ["CU_NUMBER", *accounts.values()]
        ):
            found = (round(float(value)) if value else None for value in values)
            amounts.setdefault(charter, {}).update(zip(accounts, found, strict=True))
    others: dict[str, list[str]] = {}
    if quarter >= constants.TRADE_NAMES_FROM:
        for charter, name in _table(
            archive, "tradenames.txt", ["CU_NUMBER", "TRADENAME"]
        ):
            others.setdefault(charter, []).append(name)
    state = "CHARTERSTATE" if quarter >= constants.CHARTER_STATE_FROM else "STATE"
    known = ["CU_NUMBER", "CU_NAME", "CITY", state, "CU_TYPE", "CYCLE_DATE"]
    credit_unions = []
    for charter, name, city, code, kind, day in _table(archive, "foicu.txt", known):
        month, _, year = day.split(" ")[0].split("/")
        if f"{year}-Q{int(month) // 3}" != quarter:
            raise ValueError(f"a report of {day}")
        names = tuple(dict.fromkeys(others.get(charter, [])))
        credit_unions.append(
            CreditUnion(
                int(charter), name, names, city, code, KINDS[kind], **amounts[charter]
            )
        )
    return credit_unions


def parse(content: bytes, quarter: str) -> tuple[CreditUnion, ...]:
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            return tuple(_read(archive, quarter))
    except (zipfile.BadZipFile, LookupError, ValueError, StopIteration) as exc:
        raise UpstreamError(
            f"NCUA's file for {quarter} has an unexpected layout: {exc!r}"
        ) from exc


async def load(quarters: list[str]) -> list[Quarter]:
    known = await links()

    async def one(quarter: str) -> Quarter:
        async def read() -> Quarter:
            file = await get_file(known[quarter])
            found = await asyncio.to_thread(parse, file.content, quarter)
            return Quarter(quarter, found, known[quarter], file.retrieved_at, False)

        kept, cached = await cache.load(known[quarter], read, constants.FILE_SECONDS)
        return kept._replace(cached=cached)

    return await together([lambda quarter=q: one(quarter) for q in quarters])


def provenance(read: list[Quarter]) -> Provenance:
    """Of one file, or of the page that links to several."""
    return Provenance(
        source="ncua-call-reports",
        url=read[0].url if len(read) == 1 else PAGE,
        queried_at=max(quarter.retrieved_at for quarter in read),
        cached=all(quarter.cached for quarter in read),
        licence=constants.LICENCE,
    )


def cite(read: list[Quarter]) -> str:
    quarters = sorted(quarter.quarter for quarter in read)
    covered = quarters[0] if len(quarters) == 1 else f"{quarters[0]} to {quarters[-1]}"
    return (
        f"{constants.AGENCY}, 5300 Call Report Quarterly Data, {covered}, {PAGE}, "
        f"retrieved {provenance(read).queried_at:%Y-%m-%d}."
    )
