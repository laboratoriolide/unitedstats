"""National income and product accounts, from BEA's flat files.

SeriesRegister.txt says which series sits on each line of each table. The values are
in one file per frequency, with one row per series and period.
"""

import asyncio
import csv
import re
from typing import NamedTuple

from unitedstats.bea import constants, request
from unitedstats.bea.files import fetch, provenance
from unitedstats.bea.schemas import (
    LineInfo,
    NationalResult,
    NationalSeries,
    Observation,
    TableLines,
)
from unitedstats.core.errors import InvalidInput, NotFound, UpstreamError

FREQUENCY_NAMES = {"A": "annual", "Q": "quarterly", "M": "monthly"}


class Line(NamedTuple):
    line: int
    label: str
    code: str
    metric: str
    calculation: str
    scale: str


def units(line: Line, frequency: constants.Frequency | None = None) -> str:
    if line.calculation.startswith("Percent change"):
        # The register says "annual rate" for the series, and the annual file holds
        # the plain change from year to year.
        return "Percent change" if frequency == "A" else line.calculation
    if line.metric in ("Ratio", "Current Dollar Ratios", "Chained Dollar Ratios"):
        return "Percent, ratio or dollars per person, as the label or title says"
    base = constants.LEVELS.get(line.metric)
    if base is None:
        return f"{line.metric}, in units of 10^{line.scale.lstrip('-')}"
    return base if line.calculation == "Level" else f"{base}, change"


def period(text: str) -> str:
    """'2026Q3' -> '2026-Q3', '2026M11' -> '2026-11', '2026' as it is."""
    return text.replace("Q", "-Q").replace("M", "-")


def read_tables(content: bytes) -> dict[str, str]:
    """Table ID -> title."""
    rows = list(csv.reader(content.decode("utf-8-sig").splitlines()))
    if not rows or rows[0] != ["TableId", "TableTitle"]:
        raise UpstreamError("BEA's list of tables has changed its layout.")
    return {row[0]: row[1] for row in rows[1:] if len(row) == 2}


def read_register(content: bytes) -> dict[str, list[Line]]:
    """Table ID -> its lines, in table order."""
    rows = csv.reader(content.decode("utf-8-sig").splitlines())
    header = next(rows, [])
    if header[:6] != [
        "%SeriesCode",
        "SeriesLabel",
        "MetricName",
        "CalculationType",
        "DefaultScale",
        "TableId:LineNo",
    ]:
        raise UpstreamError("BEA's list of series has changed its layout.")
    tables: dict[str, list[Line]] = {}
    for code, label, metric, calculation, scale, places, *_ in rows:
        for place in places.split("|"):
            table, _, number = place.partition(":")
            if number.isdigit():
                tables.setdefault(table, []).append(
                    Line(int(number), label, code, metric, calculation, scale)
                )
    for lines in tables.values():
        lines.sort()
    return tables


def read_values(content: bytes, code: str) -> dict[str, float | None]:
    """Period -> value for one series. The file keeps each series' rows together."""
    prefix = f"\n{code},".encode()
    start = content.find(prefix)
    values: dict[str, float | None] = {}
    while start != -1 and content.startswith(prefix, start):
        end = content.find(b"\n", start + 1)
        row = content[start + 1 : end if end != -1 else None].decode()
        _, when, text = next(csv.reader([row]))
        try:
            values[period(when)] = float(text.replace(",", ""))
        except ValueError:
            values[period(when)] = None
        start = end
    return values


async def _table(table: str) -> tuple[str, str, list[Line]]:
    table = request.national_table(table)
    tables, _ = await fetch(constants.TABLE_REGISTER)
    register, _ = await fetch(constants.SERIES_REGISTER)
    title = read_tables(tables.content).get(table)
    lines = (await asyncio.to_thread(read_register, register.content)).get(table)
    if not title or not lines:
        raise NotFound(f"BEA lists no table {table}. bea_search_tables finds them.")
    return table, title, lines


async def get_lines(table: str) -> TableLines:
    table, title, lines = await _table(table)
    register, cached = await fetch(constants.SERIES_REGISTER)
    return TableLines(
        table=table,
        title=title,
        lines=[LineInfo(line=x.line, label=x.label, units=units(x)) for x in lines],
        provenance=provenance(constants.SERIES_REGISTER, register, cached),
    )


async def get_table(
    table: str,
    lines: list[int] | None,
    frequency: constants.Frequency,
    window: request.Window,
) -> NationalResult:
    table, title, found = await _table(table)
    if lines:
        missing = sorted(set(lines) - {x.line for x in found})
        if missing:
            raise InvalidInput(
                f"{table} has no line {', '.join(map(str, missing))}. "
                "bea_list_lines shows its lines."
            )
        found = [x for x in found if x.line in lines]

    url = f"{constants.NATIONAL_URL}NipaData{frequency}.txt"
    file, cached = await fetch(url)
    values = await asyncio.to_thread(
        lambda: {x.code: read_values(file.content, x.code) for x in found}
    )
    # Every line covers the same periods, so a line that ends early is not passed off
    # as current.
    periods = window.keep(list({p for v in values.values() for p in v}))
    name = FREQUENCY_NAMES[frequency]
    if not periods:
        raise NotFound(
            f"BEA has no {name} data for {table} in those periods. Try another "
            "frequency (A, Q or M) or other years."
        )
    if len(periods) * len(found) > constants.MAX_VALUES:
        raise InvalidInput(
            f"That is {len(periods) * len(found):,} values; the limit is "
            f"{constants.MAX_VALUES:,}. Choose lines or fewer periods."
        )
    series = [
        NationalSeries(
            line=x.line,
            label=x.label,
            units=units(x, frequency),
            series_code=x.code,
            observations=[
                Observation(period=p, value=values[x.code][p])
                for p in periods
                if p in values[x.code]
            ],
        )
        for x in found
    ]
    warnings = [
        f"No {name} data for line {s.line} ({s.label}) in those periods."
        for s in series
        if not s.observations
    ]
    if frequency != "A" and any(s.units.startswith("Millions of") for s in series):
        warnings.append(
            "Unless the title or units say otherwise, BEA gives quarterly and monthly "
            "flows such as GDP and income seasonally adjusted at annual rates: do not "
            "add periods up."
        )
    dated = f"file of {file.last_modified:%Y-%m-%d}, " if file.last_modified else ""
    return NationalResult(
        table=table,
        title=title,
        file_date=file.last_modified,
        series=[s for s in series if s.observations],
        citation=(
            "U.S. Bureau of Economic Analysis, National Income and Product Accounts, "
            f"{re.sub(r'[.]$', '', title)}, {name}, {dated}{url}, "
            f"retrieved {file.retrieved_at:%Y-%m-%d}."
        ),
        warnings=warnings,
        provenance=provenance(url, file, cached),
    )
