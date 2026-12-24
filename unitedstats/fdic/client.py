"""Calls to the FDIC's BankFind Suite API, and the arguments the tools accept."""

import re
from datetime import UTC, datetime
from typing import Any, NamedTuple
from urllib.parse import urlencode

from unitedstats.core import cache
from unitedstats.core.errors import InvalidInput, UpstreamError
from unitedstats.core.http import get_json
from unitedstats.core.models import Provenance
from unitedstats.fdic.constants import (
    BASE,
    CACHE_SECONDS,
    LICENCE,
    MAX_ROWS,
    PAGE,
    STATES,
    Dataset,
)

Row = dict[str, Any]
QUARTER_ENDS = ("0331", "0630", "0930", "1231")


class Request(NamedTuple):
    dataset: Dataset
    filters: str = ""
    # Words to look for in bank names.
    name: str = ""
    # Add the fields up over the banks that share this one.
    group_by: str = ""
    # Largest first. Without it, every row has to fit in one reply.
    largest: str = ""
    limit: int = MAX_ROWS

    @property
    def params(self) -> dict[str, str]:
        params = {}
        if self.filters:
            params["filters"] = self.filters
        if self.name:
            params["search"] = f"NAME:{self.name}"
        fields = ",".join(self.dataset.fields)
        if self.group_by:
            # The API answers with an error to a grouped request with limit=0.
            return params | {
                "agg_by": self.group_by,
                "agg_sum_fields": fields,
                "agg_limit": str(MAX_ROWS),
                "limit": "1",
            }
        if self.largest:
            params |= {"sort_by": self.largest, "sort_order": "DESC"}
        return params | {"fields": fields, "limit": str(self.limit)}

    @property
    def url(self) -> str:
        query = urlencode(self.params, safe=":,!()*")
        return f"{BASE}{self.dataset.endpoint}?{query}"


class Reply(NamedTuple):
    rows: list[Row]
    # Rows that match, before any grouping or limit.
    total: int
    # The day FDIC loaded this dataset into the API.
    loaded: str
    provenance: Provenance


async def fetch(request: Request) -> Reply:
    hit: Reply | None = cache.get(request.url)
    if hit is not None:
        return hit._replace(
            provenance=hit.provenance.model_copy(update={"cached": True})
        )
    payload = await get_json(BASE + request.dataset.endpoint, request.params)
    try:
        rows: list[Row] = [item["data"] for item in payload["data"]]
        total = int(payload["meta"]["total"])
        loaded = str(payload["meta"]["index"]["createTimestamp"])[:10]
        # Without a match, a grouped reply has no groups.
        sent = sum(r["count"] for r in rows) if request.group_by else len(rows)
    except (KeyError, TypeError, ValueError) as exc:
        raise UpstreamError("FDIC answered in an unexpected shape.") from exc
    expected = min(total, request.limit) if request.largest or request.name else total
    if sent != expected:
        raise UpstreamError(f"FDIC has {total} rows for this request but sent {sent}.")
    reply = Reply(
        rows,
        total,
        loaded,
        Provenance(
            source="fdic-bankfind-suite-api",
            url=request.url,
            queried_at=datetime.now(UTC),
            cached=False,
            licence=LICENCE,
        ),
    )
    cache.put(request.url, reply, CACHE_SECONDS)
    return reply


def cite(dataset: Dataset, through: str, reply: Reply) -> str:
    return (
        f"Federal Deposit Insurance Corporation, BankFind Suite API, {dataset.title}, "
        f"{PAGE}, {through}, loaded by FDIC on {reply.loaded}, "
        f"retrieved {reply.provenance.queried_at:%Y-%m-%d}."
    )


def number(row: Row, field: str) -> float | None:
    value = row.get(field)
    return None if value is None or value == "" else float(value)


def whole(row: Row, field: str) -> int | None:
    value = number(row, field)
    return None if value is None else int(value)


def text(row: Row, field: str) -> str | None:
    # FDIC writes "0" for some missing names.
    value = str(row.get(field) or "").strip()
    return None if value in ("", "0") else value


def iso_date(value: str | None) -> str | None:
    """'3/10/2023' -> '2023-03-10'. FDIC writes 12/31/9999 for a date still to come."""
    if not value or value.endswith("9999"):
        return None
    try:
        return datetime.strptime(value, "%m/%d/%Y").date().isoformat()
    except ValueError as exc:
        raise UpstreamError(f"FDIC sent {value!r} as a date.") from exc


def check_state(state: str | None) -> str | None:
    """The two-letter code of 'TX' or 'Texas'."""
    if state is None:
        return None
    wanted = state.strip().casefold()
    for code, name in STATES.items():
        if wanted in (code.casefold(), name.casefold()):
            return code
    raise InvalidInput(f"{state!r} is not a state. Write it like 'TX' or 'Texas'.")


def check_quarter(value: str | None) -> str | None:
    if value is None:
        return None
    value = value.strip().upper()
    if not re.fullmatch(r"\d{4}-Q[1-4]", value, re.ASCII):
        raise InvalidInput(f"{value!r} is not a quarter. Write it like '2026-Q3'.")
    return value


def check_year(value: str | None) -> str | None:
    if value is None:
        return None
    value = value.strip()
    if not re.fullmatch(r"\d{4}", value, re.ASCII):
        raise InvalidInput(f"{value!r} is not a year. Write it like '2025'.")
    return value


def check_order(start: str | None, end: str | None) -> None:
    if start and end and start > end:
        raise InvalidInput(f"The start, {start}, is after the end, {end}.")


def quarter_day(quarter: str) -> str:
    """'2026-Q3' -> '20260930', as FDIC writes it."""
    return quarter[:4] + QUARTER_ENDS[int(quarter[-1]) - 1]


def quarter_of(day: str) -> str:
    return f"{day[:4]}-Q{QUARTER_ENDS.index(day[4:]) + 1}"


def between(field: str, start: str | None, end: str | None) -> str:
    return f"{field}:[{start or '*'} TO {end or '*'}]"


def both(*filters: str | None) -> str:
    return " AND ".join(f for f in filters if f)
