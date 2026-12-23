"""National income and product accounts: the API's NIPA dataset."""

import re
from datetime import UTC, datetime
from typing import NamedTuple

from unitedstats.bea import api, constants, request
from unitedstats.bea.schemas import (
    LineInfo,
    NationalResult,
    NationalSeries,
    Observation,
    TableLines,
)
from unitedstats.core import cache
from unitedstats.core.errors import InvalidInput, NotFound, UpstreamError

FREQUENCY_NAMES = {"A": "annual", "Q": "quarterly", "M": "monthly"}


class Line(NamedTuple):
    line: int
    label: str
    series_code: str
    units: str
    values: dict[str, float | None]


class Table(NamedTuple):
    lines: list[Line]
    notes: list[str]
    retrieved_at: datetime


def units(metric: str, calculation: str, frequency: constants.Frequency) -> str:
    """BEA gives a metric ('Current Dollars') and a calculation ('Level')."""
    if calculation.startswith("Percent change"):
        # BEA says "annual rate" for the series, but annual data hold the plain
        # change from year to year.
        return "Percent change" if frequency == "A" else calculation
    if "Ratio" in metric:
        return "Percent, ratio or dollars per person, as the label or title says"
    base = constants.LEVELS.get(metric, f"{metric}, as the table's notes say")
    return base if calculation == "Level" else f"{base}, change"


async def load(table: str, frequency: constants.Frequency) -> tuple[Table, bool]:
    """Every line and period of a table, and whether it came from the cache."""
    key = f"bea|{table}|{frequency}"
    hit: Table | None = cache.get(key)
    if hit is not None:
        return hit, True
    reply = await api.call(
        "GetData",
        datasetname="NIPA",
        TableName=table,
        Frequency=frequency,
        Year="ALL",
    )
    lines: dict[int, Line] = {}
    try:
        for row in api.rows(reply.results, "Data"):
            line = lines.setdefault(
                int(row["LineNumber"]),
                Line(
                    int(row["LineNumber"]),
                    row["LineDescription"].strip(),
                    row["SeriesCode"],
                    units(row["METRIC_NAME"], row["CL_UNIT"], frequency),
                    {},
                ),
            )
            line.values[api.period(row["TimePeriod"])] = api.number(row["DataValue"])
    except (KeyError, ValueError) as exc:
        raise UpstreamError("BEA answered in an unexpected shape.") from exc
    if not lines:
        raise NotFound(f"BEA has no {FREQUENCY_NAMES[frequency]} data for {table}.")
    result = Table(
        [lines[n] for n in sorted(lines)], api.notes(reply.results), reply.retrieved_at
    )
    cache.put(key, result, api.seconds_to_refresh(datetime.now(UTC)))
    return result, False


def _title(table: str, notes: list[str]) -> str:
    # The notes start with the title, then the units and the date.
    found = next((n for n in notes if n.startswith("Table ")), table)
    return constants.NATIONAL_TABLES.get(table, found)


async def get_lines(table: str) -> TableLines:
    table = request.national_table(table)
    # Most tables have annual data; the monthly and some quarterly ones do not.
    order: list[constants.Frequency] = ["A", "Q", "M"]
    if "Month" in constants.NATIONAL_TABLES.get(table, ""):
        order = ["M", "Q", "A"]
    for frequency in order:
        try:
            data, cached = await load(table, frequency)
            break
        except NotFound:
            if frequency == order[-1]:
                raise
    return TableLines(
        table=table,
        title=_title(table, data.notes),
        lines=[LineInfo(line=x.line, label=x.label, units=x.units) for x in data.lines],
        provenance=api.provenance(data.retrieved_at, cached),
    )


async def get_table(
    table: str,
    lines: list[int] | None,
    frequency: constants.Frequency,
    window: request.Window,
) -> NationalResult:
    table = request.national_table(table)
    name = FREQUENCY_NAMES[frequency]
    try:
        data, cached = await load(table, frequency)
    except NotFound as exc:
        raise NotFound(
            f"{exc} That was {table}, {name}. Try another frequency (A, Q or M), or "
            "bea_search_tables."
        ) from exc
    found = data.lines
    if lines:
        missing = sorted(set(lines) - {x.line for x in found})
        if missing:
            raise InvalidInput(
                f"{table} has no line {', '.join(map(str, missing))}. "
                "bea_list_lines shows its lines."
            )
        found = [x for x in found if x.line in lines]

    # Every line covers the same periods, so a line that ends early is not passed off
    # as current.
    periods = window.keep(list({p for x in found for p in x.values}))
    if not periods:
        raise NotFound(f"BEA has no {name} data for {table} in those years.")
    if len(periods) * len(found) > constants.MAX_VALUES:
        raise InvalidInput(
            f"That is {len(periods) * len(found):,} values; the limit is "
            f"{constants.MAX_VALUES:,}. Choose lines or fewer periods."
        )
    series = [
        NationalSeries(
            line=x.line,
            label=x.label,
            units=x.units,
            series_code=x.series_code,
            observations=[
                Observation(period=p, value=x.values[p])
                for p in periods
                if p in x.values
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
            "Unless the title, units or notes say otherwise, BEA gives quarterly and "
            "monthly flows such as GDP and income seasonally adjusted at annual rates: "
            "do not add periods up."
        )
    title = _title(table, data.notes)
    revised = re.search(r"LastRevised:\s*(\w+ \d+, \d{4})", " ".join(data.notes))
    dated = f"last revised {revised[1]}, " if revised else ""
    return NationalResult(
        table=table,
        title=title,
        last_revised=revised[1] if revised else None,
        notes=data.notes,
        series=[s for s in series if s.observations],
        citation=(
            "U.S. Bureau of Economic Analysis, National Income and Product Accounts, "
            f"{title.rstrip('.')}, {name}, {dated}BEA Data API, "
            f"retrieved {data.retrieved_at:%Y-%m-%d}."
        ),
        warnings=warnings,
        provenance=api.provenance(data.retrieved_at, cached),
    )
