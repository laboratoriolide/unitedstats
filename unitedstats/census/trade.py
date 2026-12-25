"""U.S. trade in goods with each partner, from one spreadsheet that has every year."""

import re
from calendar import month_name
from collections.abc import Iterable
from io import BytesIO
from typing import Literal, NamedTuple

from openpyxl import load_workbook

from unitedstats.census import constants, files
from unitedstats.census.schemas import PartnerTrade, TradeObservation, TradeResult
from unitedstats.core import cache
from unitedstats.core.errors import InvalidInput, NotFound

MONTHS = [name[:3].upper() for name in month_name[1:]]
WORLD = "0015"  # World, not seasonally adjusted, like every country row
WORLD_ADJUSTED = "0004"
WORLDS = {WORLD, WORLD_ADJUSTED}
MAX_OBSERVATIONS = 600
UNITS = "Millions of U.S. dollars, nominal, goods on a Census basis"
HEADLINE = (
    "This is not the headline trade deficit, which covers goods and services on a "
    "balance-of-payments basis, seasonally adjusted. These figures are for goods only, "
    "on a Census basis."
)
ALL = "all countries"
ALIASES = {
    "world": WORLD,
    "total": WORLD,
    "eu": "0003",
    "uk": "4120",
    "great britain": "4120",
    "myanmar": "5460",
    "ivory coast": "7480",
    "czechia": "4351",
    "north macedonia": "4794",
    "nauru": "6862",
}


class Year(NamedTuple):
    name: str
    exports: tuple[float, ...]  # twelve months, then the year
    imports: tuple[float, ...]


class TradeFile(NamedTuple):
    rows: dict[str, dict[int, Year]]  # country code -> year -> figures
    latest_year: int
    latest_month: int


def parse(content: bytes) -> TradeFile:
    sheet = load_workbook(BytesIO(content), read_only=True).worksheets[0]
    table = sheet.iter_rows(values_only=True)
    at = {str(name).strip(): i for i, name in enumerate(next(table))}
    exports = [at[f"E{month}"] for month in [*MONTHS, "YR"]]
    imports = [at[f"I{month}"] for month in [*MONTHS, "YR"]]
    rows: dict[str, dict[int, Year]] = {}
    for row in table:
        if row[at["year"]] is None:
            continue
        rows.setdefault(str(row[at["CTY_CODE"]]), {})[int(str(row[at["year"]]))] = Year(
            str(row[at["CTYNAME"]]).strip(),
            tuple(float(str(row[i] or 0)) for i in exports),
            tuple(float(str(row[i] or 0)) for i in imports),
        )
    # Months not published yet are zeros, and so are months without trade. World
    # trade is never zero, so its last month with trade is the last one published.
    latest_year = max(rows[WORLD])
    world = rows[WORLD][latest_year]
    latest_month = max(m for m in range(12) if world.exports[m]) + 1
    return TradeFile(rows, latest_year, latest_month)


def adjustment(code: str) -> str:
    return ("" if code == WORLD_ADJUSTED else "not ") + "seasonally adjusted"


def units(codes: Iterable[str]) -> str:
    kinds = {adjustment(code) for code in codes}
    if len(kinds) > 1:
        return f"{UNITS}, not seasonally adjusted except code {WORLD_ADJUSTED}"
    return f"{UNITS}, {kinds.pop()}"


def _words(text: str) -> frozenset[str]:
    # "South Korea" finds "Korea, South".
    return frozenset(re.findall(r"[a-z]+", text.lower())) - {"the", "of", "and"}


def _code(partner: str, data: TradeFile, warnings: list[str]) -> str:
    text = partner.strip()
    code = ALIASES.get(text.lower(), text)
    if code in data.rows:
        return code
    names = {c: years[max(years)].name for c, years in data.rows.items()}
    wanted = _words(text)
    if not wanted:
        raise InvalidInput(f"Not a country name or code: {partner!r}")
    same = [c for c, name in names.items() if _words(name) == wanted]
    if same:
        # Israel, Sudan and a few others have a second code for earlier borders.
        chosen = max(same, key=lambda c: max(data.rows[c]))
        warnings += [
            f"Census also lists {names[c]} under code {c}, for "
            f"{min(data.rows[c])}-{max(data.rows[c])}."
            for c in same
            if c != chosen
        ]
        return chosen
    near = [c for c, name in names.items() if wanted <= _words(name)]
    if len(near) == 1:
        return near[0]
    if near:
        options = "; ".join(f"{names[c]} ({c})" for c in near)
        raise InvalidInput(f"{partner!r} matches several partners: {options}")
    raise NotFound(f"Census lists no trading partner called {partner!r}.")


def observations(
    years: dict[int, Year], start: int, end: int, monthly: bool, data: TradeFile
) -> list[TradeObservation]:
    found = []
    # Only the years in the file: a caller can ask for any range.
    for year in sorted(years, reverse=True):
        if not start <= year <= end:
            continue
        last = data.latest_month if year == data.latest_year else 12
        months = range(last - 1, -1, -1) if monthly else [12]
        for m in months:
            exports, imports = years[year].exports[m], years[year].imports[m]
            partial = not monthly and last < 12
            found.append(
                TradeObservation(
                    period=f"{year}-{m + 1:02d}" if monthly else str(year),
                    # Six decimals of a million is one dollar, as in the file.
                    exports=round(exports, 6),
                    imports=round(imports, 6),
                    balance=round(exports - imports, 6),
                    months=f"January to {month_name[last]}" if partial else None,
                )
            )
    return found


async def get_trade(
    partners: list[str],
    start_year: int | None,
    end_year: int | None,
    frequency: Literal["annual", "monthly"],
) -> TradeResult:
    loaded = await files.load(
        constants.TRADE_FILE,
        parse,
        keep_seconds=cache.until_release(constants.TRADE_RELEASE),
    )
    data = loaded.value
    warnings: list[str] = []
    monthly = frequency == "monthly"
    end = end_year or data.latest_year
    start = start_year or end - (1 if monthly else 4)
    if start > end:
        raise InvalidInput("start_year is after end_year.")

    codes: list[str] = []
    for partner in partners:
        if partner.strip().lower() == ALL:
            # Codes under 1000 are regions, trade agreements and product groups.
            codes += [c for c in sorted(data.rows) if c >= "1000"]
        else:
            codes.append(_code(partner, data, warnings))
    if not codes:
        raise InvalidInput("Name at least one trading partner.")

    results = []
    for code in dict.fromkeys(codes):
        years = data.rows[code]
        rows = observations(years, start, end, monthly, data)
        name = years[max(years)].name
        if not rows:
            if len(partners) == len(codes):
                warnings.append(
                    f"No data for {name} in {start}-{end}. The file has "
                    f"{min(years)}-{max(years)}."
                )
            continue
        page = (
            f"{constants.TRADE_PAGE}c{code}.html"
            if code >= "1000"
            else constants.TRADE_FILE
        )
        results.append(
            PartnerTrade(
                code=code,
                name=name,
                observations=rows,
                citation=(
                    f"U.S. Census Bureau, U.S. Trade in Goods with {name}, "
                    # Census names a row "World, Not Seasonally Adjusted".
                    + (
                        ""
                        if "seasonally adjusted" in name.lower()
                        else f"{adjustment(code)}, "
                    )
                    + f"{page}, "
                    f"retrieved {loaded.retrieved_at:%Y-%m-%d}."
                ),
            )
        )
    if not results:
        raise NotFound(" ".join(warnings) or f"No trade data for {start}-{end}.")
    count = sum(len(p.observations) for p in results)
    if count > MAX_OBSERVATIONS:
        raise InvalidInput(
            f"That is {count} observations, and the limit is {MAX_OBSERVATIONS}. Ask "
            "for fewer partners or years."
        )
    if data.latest_month < 12 and not monthly and end >= data.latest_year:
        warnings.append(
            f"{data.latest_year} covers January to "
            f"{month_name[data.latest_month]} only. Do not compare it with a "
            "full year; use frequency='monthly' for the same months of another year."
        )
    if WORLDS & set(codes):
        warnings.append(HEADLINE)
    if WORLD_ADJUSTED in codes:
        warnings.append(
            f"Code {WORLD_ADJUSTED} is the one row that is seasonally adjusted."
        )
    return TradeResult(
        units=units(p.code for p in results),
        partners=results,
        warnings=warnings,
        provenance=loaded.provenance(
            "census-goods-trade",
            "Goods only, with no detail by product. A zero month is a month in which "
            "Census reports no trade.",
        ),
    )
