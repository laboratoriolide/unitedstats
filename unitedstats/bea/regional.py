"""State accounts: the API's Regional dataset. One request returns one line of a table
for every state and period."""

import re
from datetime import UTC, datetime
from typing import NamedTuple

from unitedstats.bea import api, constants, request
from unitedstats.bea.schemas import (
    Area,
    LineInfo,
    StateObservation,
    StateResult,
    TableLines,
)
from unitedstats.core import cache
from unitedstats.core.errors import InvalidInput, NotFound, UpstreamError


class Line(NamedTuple):
    label: str
    units: str
    last_updated: str | None
    notes: list[str]
    # Area -> period -> what BEA prints: a number, or a code such as (NA).
    areas: dict[str, dict[str, str]]
    retrieved_at: datetime


def _change(new: float | None, old: float | None) -> float | None:
    if new is None or old is None or old <= 0:
        return None
    return round(100 * (new / old - 1), 1)


def _clean(label: str, table: str) -> str:
    """'[SARPP] RPPs: All items 1/' -> 'RPPs: All items'."""
    label = label.strip().removeprefix(f"[{table}]").strip()
    return re.sub(r"\s+\d+/$", "", label)


async def load(table: str, line: int) -> tuple[Line, bool]:
    key = f"bea|{table}|{line}"
    hit: Line | None = cache.get(key)
    if hit is not None:
        return hit, True
    reply = await api.call(
        "GetData",
        datasetname="Regional",
        TableName=table,
        LineCode=str(line),
        GeoFips="STATE",
        Year="ALL",
    )
    results = reply.results
    areas: dict[str, dict[str, str]] = {}
    units = str(results.get("UnitOfMeasure") or "")
    try:
        for row in api.rows(results, "Data"):
            # An asterisk after the name points to a note about Alaska and Hawaii.
            area = areas.setdefault(row["GeoName"].rstrip(" *"), {})
            area[api.period(row["TimePeriod"])] = str(row["DataValue"]).strip()
            units = units or row["CL_UNIT"]
    except KeyError as exc:
        raise UpstreamError("BEA answered in an unexpected shape.") from exc
    if not areas:
        raise NotFound(f"BEA has no data for line {line} of {table}.")
    texts = api.notes(results)
    updated = next((t for t in texts if t.startswith("Last updated:")), "")
    result = Line(
        label=_clean(str(results.get("Statistic") or f"Line {line}"), table),
        units=units,
        last_updated=updated.removeprefix("Last updated:").strip() or None,
        notes=[t for t in texts if t != updated],
        areas=areas,
        retrieved_at=reply.retrieved_at,
    )
    cache.put(key, result, api.seconds_to_refresh(datetime.now(UTC)))
    return result, False


def _title(table: str) -> str:
    return constants.REGIONAL_TABLES.get(table, (table,))[0]


async def get_lines(table: str) -> TableLines:
    table = request.regional_table(table)
    key = f"bea|{table}|lines"
    hit: TableLines | None = cache.get(key)
    if hit is not None:
        return hit
    reply = await api.call(
        "GetParameterValuesFiltered",
        datasetname="Regional",
        TargetParameter="LineCode",
        TableName=table,
    )
    lines = [
        LineInfo(line=int(row["Key"]), label=_clean(str(row["Desc"]), table))
        for row in api.rows(reply.results, "ParamValue")
        if str(row.get("Key", "")).isdigit()
    ]
    if not lines:
        raise NotFound(f"BEA lists no lines for {table}.")
    result = TableLines(
        table=table,
        title=_title(table),
        lines=sorted(lines, key=lambda x: x.line),
        provenance=api.provenance(reply.retrieved_at, cached=False),
    )
    cache.put(key, result, api.seconds_to_refresh(datetime.now(UTC)))
    return result


async def get_states(
    table: str,
    line: int,
    states: list[str] | None,
    window: request.Window,
    percent_change: bool,
) -> StateResult:
    wanted = request.areas(states)
    table = request.regional_table(table)
    try:
        data, cached = await load(table, line)
    except NotFound as exc:
        raise NotFound(
            f"{exc} That was line {line} of {table}. bea_list_lines shows its lines."
        ) from exc
    if percent_change and data.units.startswith("Percent"):
        raise InvalidInput(f"Line {line} of {table} is already a change or a share.")

    periods = sorted({p for values in data.areas.values() for p in values})
    kept = window.keep(periods)
    if not kept:
        raise NotFound(f"{table} covers {periods[0]} to {periods[-1]}.")
    names = wanted or [n for n in data.areas if n in constants.STATES.values()]
    if len(names) * len(kept) > constants.MAX_VALUES:
        raise InvalidInput(
            f"That is {len(names) * len(kept):,} values; the limit is "
            f"{constants.MAX_VALUES:,}. Choose states or fewer periods."
        )

    before = dict(zip(periods[1:], periods[:-1], strict=True))
    areas = []
    for name in names:
        values = data.areas.get(name)
        if values is None:
            continue
        observations = []
        for p in kept:
            text = values.get(p, "")
            value = api.number(text)
            change = None
            if percent_change and p in before:
                change = _change(value, api.number(values.get(before[p], "")))
            observations.append(
                StateObservation(
                    period=p,
                    value=value,
                    percent_change=change,
                    note=(text or "No row for this period") if value is None else None,
                )
            )
        areas.append(Area(area=name, observations=observations))
    if not areas:
        raise NotFound(f"{table} has no data for {', '.join(names)}.")
    if wanted is None:

        def rank(area: Area) -> tuple[bool, float]:
            value = area.observations[0].value
            return area.area != "United States", -value if value is not None else 1e99

        areas.sort(key=rank)

    warnings = [f"{table} has no data for {n}." for n in names if n not in data.areas]
    if table == "SARPP" and (len(kept) > 1 or percent_change):
        warnings.append(
            "Each year's price parities are relative to that year's US average, so a "
            "change between years is not inflation. For that use SAIRPD."
        )
    if table.startswith("SQ") and percent_change:
        warnings.append(
            "percent_change is the change over one quarter, not the annual rate BEA "
            "uses in its headlines."
        )
    updated = (data.last_updated or "").split("--")[0].strip(" .")
    dated = f"last updated {updated}, " if updated else ""
    return StateResult(
        table=table,
        title=_title(table),
        line=line,
        label=data.label,
        units=data.units,
        last_updated=data.last_updated,
        notes=data.notes,
        areas=areas,
        citation=(
            f"U.S. Bureau of Economic Analysis, {table}: {_title(table)}, line {line}, "
            f"{dated}BEA Data API, retrieved {data.retrieved_at:%Y-%m-%d}."
        ),
        warnings=warnings,
        provenance=api.provenance(data.retrieved_at, cached),
    )
