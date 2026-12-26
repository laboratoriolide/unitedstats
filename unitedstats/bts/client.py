"""Downloads the two BTS datasets from data.bts.gov and reads their months."""

import json
from typing import Any, NamedTuple
from urllib.parse import urlencode

from unitedstats.bts.constants import (
    BASE,
    CACHE_SECONDS,
    LICENCE,
    PAGE_SIZE,
    RIGHT_VALUES,
    SERIES,
    Dataset,
)
from unitedstats.core import cache
from unitedstats.core.errors import UpstreamError
from unitedstats.core.http import get_file
from unitedstats.core.models import Provenance


class Table(NamedTuple):
    # Month -> column -> value, for the values that BTS gives.
    months: dict[str, dict[str, float]]
    # Column and month -> the values, where BTS lists a month twice and they differ.
    conflicts: dict[tuple[str, str], list[float]]
    # The day BTS last changed the dataset.
    updated: str
    provenance: Provenance


def columns(dataset: Dataset) -> list[str]:
    """Every column the tool can use, so that one download serves all calls."""
    used = [s for s in SERIES.values() if s.dataset == dataset]
    names = [name for s in used for name in (*s.fields, s.adjusted) if name]
    return list(dict.fromkeys(names))


def address(dataset: Dataset, fields: list[str]) -> str:
    query = {
        "$select": ",".join([dataset.date, *fields]),
        "$order": dataset.date,
        "$limit": str(PAGE_SIZE),
    }
    return f"{BASE}{dataset.code}.json?{urlencode(query, safe='$,')}"


def _read(rows: Any, dataset: Dataset) -> tuple[dict[str, dict[str, float]], Any]:
    found: dict[str, dict[str, set[float]]] = {}
    try:
        for row in rows:
            month = found.setdefault(row[dataset.date][:7], {})
            for field in columns(dataset):
                # The API leaves a column out of a row that has no value.
                if row.get(field) is not None:
                    month.setdefault(field, set()).add(float(row[field]))
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        raise UpstreamError("BTS answered in an unexpected shape.") from exc
    if len(rows) >= PAGE_SIZE:
        raise UpstreamError(f"BTS cut its reply at {PAGE_SIZE} rows.")
    sent = {field for month in found.values() for field in month}
    if missing := [field for field in columns(dataset) if field not in sent]:
        raise UpstreamError(f"BTS sent nothing for {', '.join(missing)}.")
    months: dict[str, dict[str, float]] = {}
    conflicts = {}
    for month_name, values in found.items():
        months[month_name] = {}
        for field, given in values.items():
            right = RIGHT_VALUES.get((field, month_name))
            if len(given) == 1:
                months[month_name][field] = next(iter(given))
            elif right in given:
                months[month_name][field] = right
            else:
                conflicts[field, month_name] = sorted(given)
    return months, conflicts


async def fetch(dataset: Dataset) -> Table:
    url = address(dataset, columns(dataset))

    async def make() -> Table:
        file = await get_file(url)
        try:
            rows = json.loads(file.content)
        except ValueError as exc:
            raise UpstreamError(f"{url} did not answer with JSON.") from exc
        months, conflicts = _read(rows, dataset)
        changed = file.last_modified
        return Table(
            months,
            conflicts,
            f"{changed:%Y-%m-%d}" if changed else "",
            Provenance(
                source="bts-open-data-api",
                url=url,
                queried_at=file.retrieved_at,
                cached=False,
                licence=LICENCE,
            ),
        )

    table, cached = await cache.load(url, make, CACHE_SECONDS)
    if not cached:
        return table
    return table._replace(
        provenance=table.provenance.model_copy(update={"cached": True})
    )
