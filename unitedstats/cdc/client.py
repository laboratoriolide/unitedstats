"""Calls to data.cdc.gov, and the periods and places the tools accept."""

import re
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any, NamedTuple
from urllib.parse import urlencode

from unitedstats.cdc.constants import (
    BASE,
    CACHE_SECONDS,
    LICENCE,
    NATION,
    NOTICE,
    PAGE_SIZE,
    Dataset,
)
from unitedstats.core import cache
from unitedstats.core.errors import InvalidInput, NotFound, UpstreamError
from unitedstats.core.http import get_json
from unitedstats.core.models import Provenance

MAX_ROWS = 1_000

FORMATS = {
    "month": (re.compile(r"\d{4}-(0[1-9]|1[0-2])"), "'2026-08'"),
    "quarter": (re.compile(r"\d{4}-Q[1-4]"), "'2025-Q3'"),
    "year": (re.compile(r"\d{4}"), "'2017'"),
}

# The API leaves a field out where it has no value.
Row = dict[str, str]


class Request(NamedTuple):
    dataset: Dataset
    # The values to keep of each column.
    filters: dict[str, list[str]]
    # Columns read besides the dataset's own.
    extra: tuple[str, ...] = ()
    # A column that must have a value.
    needs: str | None = None

    @property
    def fields(self) -> tuple[str, ...]:
        """The columns the tools and scripts use."""
        return self.dataset.fields + self.extra

    @property
    def where(self) -> str:
        parts = []
        for field, values in self.filters.items():
            listed = ",".join("'" + v.replace("'", "''") + "'" for v in values)
            parts.append(f"`{field}` in({listed})")
        if self.needs:
            parts.append(f"{self.needs} IS NOT NULL")
        return " AND ".join(parts)

    @property
    def params(self) -> dict[str, str]:
        return {
            # The filtered columns too, to check that the filter was applied.
            "$select": ",".join(
                f"`{name}`" for name in dict.fromkeys((*self.fields, *self.filters))
            ),
            "$where": self.where,
            "$limit": str(PAGE_SIZE),
        }

    @property
    def url(self) -> str:
        return f"{BASE}{self.dataset.code}.json?{urlencode(self.params, safe='$,')}"


class Window(NamedTuple):
    """The periods to keep: from start to end, or the newest few of each series."""

    start: str | None
    end: str | None
    newest: int


class Reply(NamedTuple):
    rows: list[Row]
    provenance: Provenance


async def fetch(request: Request) -> Reply:
    hit: Reply | None = cache.get(request.url)
    if hit is not None:
        return Reply(hit.rows, hit.provenance.model_copy(update={"cached": True}))
    rows: Any = await get_json(f"{BASE}{request.dataset.code}.json", request.params)
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise UpstreamError("CDC answered in an unexpected shape.")
    if len(rows) >= PAGE_SIZE:
        raise UpstreamError(f"CDC cut its reply at {PAGE_SIZE} rows.")
    for field, values in request.filters.items():
        if any(row.get(field) not in values for row in rows):
            raise UpstreamError(f"CDC sent rows with another {field} than asked for.")
    reply = Reply(
        rows,
        Provenance(
            source="cdc-open-data-api",
            url=request.url,
            queried_at=datetime.now(UTC),
            cached=False,
            licence=LICENCE,
            notice=NOTICE,
        ),
    )
    cache.put(request.url, reply, CACHE_SECONDS)
    return reply


def text(row: Row, field: str) -> str:
    try:
        return row[field]
    except KeyError:
        raise UpstreamError(f"CDC sent a row with no {field}.") from None


def number(row: Row, field: str) -> float | None:
    try:
        return float(row[field]) if field in row else None
    except (TypeError, ValueError):
        raise UpstreamError(f"CDC sent {row[field]!r} as {field}.") from None


def count(row: Row, field: str) -> int | None:
    value = number(row, field)
    return None if value is None else int(value)


def window(start: str | None, end: str | None, kind: str, newest: int) -> Window:
    pattern, example = FORMATS[kind]
    start, end = start and start.strip(), end and end.strip()
    for given in (start, end):
        if given is not None and not pattern.fullmatch(given):
            raise InvalidInput(f"{given!r} is not a {kind}. Write it like {example}.")
    if start and end and start > end:
        raise InvalidInput(f"The start, {start}, is after the end, {end}.")
    return Window(start, end, newest)


def places(given: Sequence[str] | None, allowed: Sequence[str]) -> list[str]:
    """The names as CDC writes them. None means the nation."""
    if given is None:
        return [NATION]
    names = {name.lower(): name for name in allowed}
    unknown = [name for name in given if name.strip().lower() not in names]
    if unknown or not given:
        raise InvalidInput(
            f"Unknown places: {', '.join(unknown) or 'none given'}. Write full names. "
            f"This source has: {', '.join(allowed)}."
        )
    return list(dict.fromkeys(names[name.strip().lower()] for name in given))


def chosen_or(values: Sequence[str] | None, default: str) -> list[str]:
    if values is None:
        return [default]
    if not values:
        raise InvalidInput("Give at least one value in each list, or leave it out.")
    return list(values)


def keep[T](
    rows: list[tuple[str, str, T]], chosen: Window, dataset: Dataset
) -> list[T]:
    """From (period, series, row), the rows inside the window, newest period first."""
    if chosen.start is None and chosen.end is None:
        periods: dict[str, set[str]] = {}
        for period, series, _ in rows:
            periods.setdefault(series, set()).add(period)
        first = {
            series: sorted(found)[-chosen.newest :][0]
            for series, found in periods.items()
        }
        kept = [r for r in rows if r[0] >= first[r[1]]]
    else:
        kept = [
            r
            for r in rows
            if (chosen.start or "") <= r[0]
            and (chosen.end is None or r[0] <= chosen.end)
        ]
    if not kept:
        have = [period for period, _, _ in rows]
        raise NotFound(
            f"{dataset.title} has nothing for that request."
            + (f" It covers {min(have)} to {max(have)}." if have else "")
        )
    if len(kept) > MAX_ROWS:
        raise InvalidInput(
            f"That is {len(kept)} rows, and the limit is {MAX_ROWS}. Ask for fewer "
            "periods, places or causes."
        )
    return [row for _, _, row in sorted(kept, key=lambda r: r[0], reverse=True)]


def cite(dataset: Dataset, through: str, provenance: Provenance) -> str:
    return (
        "Centers for Disease Control and Prevention, National Center for Health "
        f"Statistics, {dataset.title}, {dataset.page}, data through {through}, "
        f"retrieved {provenance.queried_at:%Y-%m-%d}."
    )
