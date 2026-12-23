"""Calls to the BEA Data API. The key is read from BEA_API_KEY.

BEA repeats the whole request in its reply, key included, so only the results leave
this module.
"""

import os
from datetime import UTC, datetime, timedelta
from typing import Any, NamedTuple

from unitedstats.bea import constants
from unitedstats.core.errors import NotFound, UpstreamError, UpstreamUnavailable
from unitedstats.core.http import get_json
from unitedstats.core.models import Provenance


class Reply(NamedTuple):
    results: dict[str, Any]
    retrieved_at: datetime


def seconds_to_refresh(now: datetime) -> float:
    refresh = now.replace(
        hour=constants.REFRESH_HOUR_UTC, minute=0, second=0, microsecond=0
    )
    if refresh <= now:
        refresh += timedelta(days=1)
    return (refresh - now).total_seconds()


async def call(method: str, **params: str) -> Reply:
    key = os.environ.get("BEA_API_KEY", "").strip()
    if not key:
        raise UpstreamUnavailable(
            "BEA data needs a free key, and this server has none. Get one at "
            f"{constants.SIGNUP_URL} and set it as BEA_API_KEY."
        )
    payload = await get_json(
        constants.API_URL,
        {"UserID": key, "method": method, "ResultFormat": "JSON", **params},
    )
    body = payload.get("BEAAPI")
    if not isinstance(body, dict):
        raise UpstreamError("BEA answered in an unexpected shape.")
    results = body.get("Results")
    if isinstance(results, list):
        results = results[0] if results else None
    error = body.get("Error") or (
        results.get("Error") if isinstance(results, dict) else None
    )
    if error:
        _refuse(error, key)
    if not isinstance(results, dict):
        raise UpstreamError("BEA answered in an unexpected shape.")
    return Reply(results, datetime.now(UTC))


def _refuse(error: Any, key: str) -> None:
    if isinstance(error, list):
        error = error[0] if error else {}
    fields = error if isinstance(error, dict) else {}
    text = str(fields.get("APIErrorDescription", "no reason given"))
    text = text.replace(key, "***")
    # 1 is an invalid key. The guide shows 7 for a spent allowance.
    if str(fields.get("APIErrorCode")) in ("1", "7"):
        raise UpstreamUnavailable(f"BEA refused the request: {text}")
    raise NotFound(f"BEA returned no data: {text}")


def rows(results: dict[str, Any], name: str) -> list[dict[str, Any]]:
    """A list in the reply. BEA sends a single item without the list around it."""
    found = results.get(name) or []
    return [found] if isinstance(found, dict) else found


def notes(results: dict[str, Any]) -> list[str]:
    texts = [
        " ".join(str(n.get("NoteText", "")).split()) for n in rows(results, "Notes")
    ]
    return list(dict.fromkeys(t for t in texts if t))


def period(text: str) -> str:
    """'2026Q3' -> '2026-Q3', '2026M11' -> '2026-11', '2026' as it is."""
    return text.replace("Q", "-Q").replace("M", "-")


def number(text: str) -> float | None:
    try:
        return float(text.replace(",", ""))
    except ValueError:
        return None


def provenance(retrieved_at: datetime, cached: bool) -> Provenance:
    return Provenance(
        source="bea-data-api",
        url=constants.API_URL,
        queried_at=retrieved_at,
        cached=cached,
        limits="100 requests and 100 MB a minute, shared by everyone using this server.",
        licence=constants.LICENCE,
        notice=constants.NOTICE,
    )
