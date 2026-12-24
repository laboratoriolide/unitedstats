"""Calls to the Fiscal Data API, and the periods the tools accept."""

import re
from datetime import UTC, date, datetime, timedelta
from typing import NamedTuple
from urllib.parse import urlencode

from unitedstats.core import cache
from unitedstats.core.errors import InvalidInput, NotFound, UpstreamError
from unitedstats.core.http import get_json
from unitedstats.core.models import Provenance
from unitedstats.treasury.constants import (
    BASE,
    CACHE_SECONDS,
    LICENCE,
    PAGE_SIZE,
    Dataset,
)

# With no dates a tool returns this many periods.
DEFAULT_PERIODS = 12
MAX_ROWS = 1_000

FORMATS = {
    "day": (re.compile(r"\d{4}-\d{2}-\d{2}"), "'2026-11-30'"),
    "month": (re.compile(r"\d{4}-\d{2}"), "'2026-11'"),
    "fiscal_year": (re.compile(r"\d{4}"), "'2026'"),
}

Row = dict[str, str | None]


class Request(NamedTuple):
    dataset: Dataset
    filter: str = ""
    sort: str = "record_date,src_line_nbr"
    size: int = PAGE_SIZE

    @property
    def params(self) -> dict[str, str]:
        params = {"fields": ",".join(self.dataset.fields), "sort": self.sort}
        if self.filter:
            params["filter"] = self.filter
        return params | {"page[size]": str(self.size), "page[number]": "1"}

    @property
    def url(self) -> str:
        return f"{BASE}{self.dataset.endpoint}?{urlencode(self.params, safe=':,[]')}"


class Reply(NamedTuple):
    rows: list[Row]
    provenance: Provenance


async def fetch(request: Request) -> Reply:
    hit: Reply | None = cache.get(request.url)
    if hit is not None:
        return Reply(hit.rows, hit.provenance.model_copy(update={"cached": True}))
    payload = await get_json(BASE + request.dataset.endpoint, request.params)
    try:
        rows: list[Row] = [
            {f: None if row[f] == "null" else row[f] for f in request.dataset.fields}
            for row in payload["data"]
        ]
        total = int(payload["meta"]["total-count"])
    except (KeyError, TypeError, ValueError) as exc:
        raise UpstreamError("Treasury answered in an unexpected shape.") from exc
    if len(rows) != min(total, request.size) or (
        request.size == PAGE_SIZE and total > PAGE_SIZE
    ):
        raise UpstreamError(
            f"Treasury has {total} rows for this request but sent {len(rows)}."
        )
    reply = Reply(
        rows,
        Provenance(
            source="treasury-fiscal-data-api",
            url=request.url,
            queried_at=datetime.now(UTC),
            cached=False,
            licence=LICENCE,
        ),
    )
    cache.put(request.url, reply, CACHE_SECONDS)
    return reply


def number(row: Row, field: str) -> float:
    value = row[field]
    if value is None:
        raise UpstreamError(f"Treasury sent no {field} for {row['record_date']}.")
    return float(value)


def optional(row: Row, field: str) -> float | None:
    return None if row[field] is None else number(row, field)


def check_period(text: str | None, kind: str) -> str | None:
    """The period as given, or an error if it is not a real one of this kind."""
    if text is None:
        return None
    text = text.strip()
    pattern, example = FORMATS[kind]
    padded = {"day": text, "month": f"{text}-01", "fiscal_year": f"{text}-01-01"}[kind]
    try:
        if not pattern.fullmatch(text):
            raise ValueError
        date.fromisoformat(padded)
    except ValueError:
        raise InvalidInput(
            f"{text!r} is not a {kind.replace('_', ' ')}. Write it like {example}."
        ) from None
    return text


def check_range(
    start: str | None, end: str | None, kind: str
) -> tuple[str | None, str | None]:
    start, end = check_period(start, kind), check_period(end, kind)
    if start and end and start > end:
        raise InvalidInput(f"The start, {start}, is after the end, {end}.")
    return start, end


def month_end(month: str) -> str:
    first = date.fromisoformat(f"{month}-01")
    return ((first + timedelta(days=31)).replace(day=1) - timedelta(days=1)).isoformat()


def date_filter(start: str | None, end: str | None) -> str:
    """An API filter on record_date, from two full dates."""
    parts = [f"record_date:gte:{start}"] if start else []
    return ",".join(parts + ([f"record_date:lte:{end}"] if end else []))


def month_filter(start: str | None, end: str | None) -> str:
    return date_filter(start and f"{start}-01", end and month_end(end))


def fiscal_year(month: str) -> int:
    """The fiscal year of '2026-11' is 2027: it starts in October."""
    year, number_ = int(month[:4]), int(month[5:7])
    return year + (number_ >= 10)


def select[T](
    periods: dict[str, T], start: str | None, end: str | None, dataset: Dataset
) -> list[T]:
    """The values from start to end, newest first; the newest few without dates."""
    keys = sorted(periods, reverse=True)
    if start is None and end is None:
        chosen = keys[:DEFAULT_PERIODS]
    else:
        chosen = [k for k in keys if (start or "") <= k and (end is None or k <= end)]
    if not chosen:
        raise NotFound(
            f"{dataset.title} has nothing for that period. It starts in {dataset.since}"
            + (f" and its newest figure is for {keys[0]}." if keys else ".")
        )
    return check_size([periods[k] for k in chosen])


def check_size[T](rows: list[T]) -> list[T]:
    if len(rows) > MAX_ROWS:
        raise InvalidInput(
            f"That is {len(rows)} rows, and the limit is {MAX_ROWS}. Ask for fewer "
            "periods or a lower frequency."
        )
    return rows


def cite(dataset: Dataset, through: str, provenance: Provenance) -> str:
    return (
        f"U.S. Department of the Treasury, Fiscal Data, {dataset.title}, "
        f"{dataset.page}, data through {through}, "
        f"retrieved {provenance.queried_at:%Y-%m-%d}."
    )
