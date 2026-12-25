"""Calls to the BLS Public Data API.

With BLS_API_KEY set the registered v2 endpoint is used; otherwise v1. The queries of a
day are few and shared by everyone, so each series is kept on its own over as many years
as one query brings, and a query asks only for the series that are not here.
"""

import os
import re
import time
from collections import Counter
from datetime import UTC, datetime, timedelta
from datetime import time as Clock
from functools import partial
from typing import Any, NamedTuple

from unitedstats.bls import constants
from unitedstats.bls.catalogue import describe
from unitedstats.bls.schemas import DataResult, Observation, SeriesData
from unitedstats.bls.series import BY_ID
from unitedstats.core import cache
from unitedstats.core.errors import (
    InvalidInput,
    NotFound,
    UpstreamError,
    UpstreamUnavailable,
)
from unitedstats.core.http import post_json
from unitedstats.core.models import Provenance
from unitedstats.core.shared import once

SERIES_ID = re.compile(r"^[A-Z0-9_#-]{3,30}$")


def _period(year: str, code: str) -> str:
    kind, number = code[0], int(code[1:])
    # M13, Q05 and S03 are BLS's codes for the annual average.
    if (kind, number) in {("M", 13), ("Q", 5), ("S", 3)} or kind == "A":
        return year
    if kind == "M":
        return f"{year}-{number:02d}"
    half = "H" if kind == "S" else kind
    return f"{year}-{half}{number}"


def parse_observation(row: dict[str, Any]) -> Observation:
    notes = [f for f in row.get("footnotes") or [] if f]
    try:
        value: float | None = float(row["value"])
    except ValueError:
        value = None
    return Observation(
        period=_period(row["year"], row["period"]),
        value=value,
        preliminary=any(f.get("code") == "P" for f in notes),
        footnotes=[f["text"] for f in notes if f.get("text")],
    )


NO_DATA = re.compile(r"No Data Available for Series (\S+) Year: (\d{4})")


def _warnings(messages: list[str], returned: set[str], years: range) -> list[str]:
    """BLS's messages, with one line per empty year instead of one per series."""
    kept = []
    empty: Counter[str] = Counter()
    for message in dict.fromkeys(messages):
        match = NO_DATA.fullmatch(message.strip())
        # "Catalog data" messages are about titles, not about the values.
        if "Catalog" in message or (
            match and (match[1] not in returned or int(match[2]) not in years)
        ):
            continue
        if match:
            empty[match[2]] += 1
        else:
            kept.append(message)
    return kept + [
        f"No data in {year} for {count} of the {len(returned)} series returned."
        for year, count in sorted(empty.items())
    ]


def resolve_request(
    series_ids: list[str],
    start_year: int | None,
    end_year: int | None,
    tier: constants.Tier,
) -> tuple[list[str], int, int]:
    """The IDs, first year and last year to ask for, checked against the limits."""
    ids = list(dict.fromkeys(s.strip().upper() for s in series_ids))
    if not ids or len(ids) > tier.max_series:
        raise InvalidInput(f"Give 1 to {tier.max_series} series IDs.")
    bad = [s for s in ids if not SERIES_ID.fullmatch(s)]
    if bad:
        raise InvalidInput(f"Not a BLS series ID: {', '.join(bad)}")
    end = end_year or datetime.now(UTC).year
    start = start_year or end - 2
    if start > end or end - start + 1 > tier.max_years:
        raise InvalidInput(f"Ask for 1 to {tier.max_years} years per call.")
    this_year = datetime.now(UTC).year
    if start < constants.FIRST_YEAR or end > this_year:
        raise InvalidInput(
            f"BLS has no data for {start}-{end}. Ask for years from "
            f"{constants.FIRST_YEAR} to {this_year}."
        )
    return ids, start, end


class Kept(NamedTuple):
    """What BLS answered about one series in one window."""

    observations: list[Observation]  # none if BLS has no such series
    messages: list[str]
    queried_at: datetime
    fresh_until: float


Window = tuple[int, int]  # first and last year


class _AllowanceSpent(Exception):
    """BLS answers no more queries today."""


SPENT = "this server has used its BLS queries until midnight, Eastern time"


def window(year: int, tier: constants.Tier) -> Window:
    """The years to ask for to get `year`: as many as BLS sends at once.

    They are the same whatever the caller asks for, so one query serves many calls.
    """
    this_year = datetime.now(UTC).year
    last = this_year - (this_year - year) // tier.max_years * tier.max_years
    return last - tier.max_years + 1, last


def _key(series_id: str, years: Window, tier: constants.Tier) -> str:
    return f"{tier.url}|{series_id}|{years[0]}-{years[1]}"


def _check_allowance(tier: constants.Tier) -> None:
    if cache.get(f"{tier.url}|spent"):
        raise _AllowanceSpent


async def _query(
    ids: list[str], years: Window, tier: constants.Tier
) -> dict[str, Kept]:
    """Ask BLS for these series, and keep each on its own."""
    _check_allowance(tier)
    asked = list(ids)
    if not BY_ID.keys().isdisjoint(ids):
        # The other headline series cost nothing more in the same query.
        spare = [
            s
            for s in BY_ID
            if s not in ids and _kept(s, years, tier, fresh=True) is None
        ]
        asked += spare[: tier.max_series - len(ids)]
    body: dict[str, Any] = {
        "seriesid": asked,
        "startyear": str(years[0]),
        "endyear": str(years[1]),
    }
    if key := os.environ.get("BLS_API_KEY"):
        body["registrationkey"] = key
    fresh_until = time.monotonic() + cache.until_release(*constants.RELEASE_TIMES)
    payload = await post_json(tier.url, body)

    messages = [str(m) for m in payload.get("message") or []]
    if payload.get("status") != "REQUEST_SUCCEEDED":
        detail = " ".join(messages) or str(payload.get("status"))
        if "daily threshold" in detail:
            # BLS does not say when the day starts again (its FAQ was read 2026-12-25).
            # Midnight in Washington is the likely hour.
            now = datetime.now(cache.EASTERN)
            midnight = datetime.combine(
                now.date() + timedelta(days=1), Clock(), cache.EASTERN
            )
            wait = midnight.timestamp() - now.timestamp()
            cache.put(f"{tier.url}|spent", True, wait)
            raise _AllowanceSpent
        raise UpstreamUnavailable(f"BLS did not process the request: {detail}")
    queried_at = datetime.now(UTC)
    try:
        raw = {s["seriesID"]: s["data"] for s in payload["Results"]["series"]}
    except (KeyError, TypeError) as exc:
        raise UpstreamError("BLS answered in an unexpected shape.") from exc

    found = {}
    for series_id in asked:
        rows = raw.get(series_id) or []
        if not rows and series_id not in ids:
            continue
        others = {s for s in asked if s != series_id}
        found[series_id] = Kept(
            [parse_observation(row) for row in rows],
            # A message without an ID is about them all.
            [m for m in messages if others.isdisjoint(re.findall(r"[\w#-]+", m))],
            queried_at,
            fresh_until,
        )
        cache.put(
            _key(series_id, years, tier), found[series_id], constants.FALLBACK_SECONDS
        )
    return found


def _kept(
    series_id: str, years: Window, tier: constants.Tier, fresh: bool
) -> Kept | None:
    kept: Kept | None = cache.get(_key(series_id, years, tier))
    if kept and fresh and kept.fresh_until <= time.monotonic():
        return None
    return kept


async def _load(
    ids: list[str], years: Window, tier: constants.Tier
) -> tuple[dict[str, Kept], bool]:
    """Each series in the window, and whether all were already here.

    Once the day's queries are spent, a series can be an old answer, or left out.
    """
    found = {s: k for s in ids if (k := _kept(s, years, tier, fresh=True))}
    cached = len(found) == len(ids)
    try:
        while missing := [s for s in ids if s not in found]:
            # One query at a time: the one under way may bring what is missing here.
            found |= await once(
                ("bls", tier.url, years), partial(_query, missing, years, tier)
            )
    except _AllowanceSpent:
        old = {s: k for s in missing if (k := _kept(s, years, tier, fresh=False))}
        return found | old, True
    return found, cached


class Read(NamedTuple):
    result: DataResult
    # Series given as they were on an earlier day, or without some or all of the years
    # asked for, because the day's queries are spent.
    old: dict[str, datetime]
    unread: list[str]


def old_figure(series_id: str, when: datetime) -> str:
    return (
        f"{series_id} is as BLS gave it on {when:%Y-%m-%d %H:%M} UTC, because "
        f"{SPENT}. A newer figure may be out: say so."
    )


def _series(
    series_id: str, observations: list[Observation], when: datetime
) -> SeriesData:
    known = describe(series_id)
    label = f"{known.title}, " if known else ""
    if known and known.seasonally_adjusted is not None:
        adjusted = "" if known.seasonally_adjusted else "not "
        label += f"{adjusted}seasonally adjusted, "
    return SeriesData(
        series_id=series_id,
        title=known.title if known else None,
        units=known.units if known else None,
        seasonally_adjusted=known.seasonally_adjusted if known else None,
        observations=observations,
        citation=(
            f"U.S. Bureau of Labor Statistics, {label}series {series_id}, "
            f"{constants.SERIES_PAGE}{series_id}, retrieved {when:%Y-%m-%d}."
        ),
    )


async def read(
    series_ids: list[str], start_year: int | None, end_year: int | None
) -> Read:
    """The series there are. None of them is an answer too, not an error."""
    tier = constants.V2 if os.environ.get("BLS_API_KEY") else constants.V1
    ids, start, end = resolve_request(series_ids, start_year, end_year, tier)
    # Newest first, like the observations.
    windows = sorted({window(start, tier), window(end, tier)}, reverse=True)
    loaded = [await _load(ids, years, tier) for years in windows]

    asked = range(start, end + 1)
    series, messages, dates = [], [], []
    old: dict[str, datetime] = {}
    unread, missing = [], []
    for series_id in ids:
        parts = [found[series_id] for found, _ in loaded if series_id in found]
        observations = [
            o for part in parts for o in part.observations if int(o.period[:4]) in asked
        ]
        messages += [m for part in parts for m in part.messages]
        dates += [part.queried_at for part in parts]
        if len(parts) < len(windows):
            unread.append(series_id)
        elif not observations:
            missing.append(series_id)
        if observations:
            when = min(part.queried_at for part in parts)
            series.append(_series(series_id, observations, when))
            if any(part.fresh_until <= time.monotonic() for part in parts):
                old[series_id] = when
    result = DataResult(
        series=series,
        warnings=[
            *(old_figure(s, when) for s, when in old.items()),
            *(
                f"{s} could not be read in full, because {SPENT}. It may have more data."
                for s in unread
            ),
            *_warnings(messages, {s.series_id for s in series}, asked),
            *(f"No data for {s} in {start}-{end}." for s in missing),
        ],
        provenance=Provenance(
            source="bls-public-data-api",
            url=tier.url,
            queried_at=min(dates, default=datetime.now(UTC)),
            cached=all(cached for _, cached in loaded),
            limits=(
                f"{tier.queries_per_day} BLS queries per day, shared by everyone "
                "using this server."
            ),
            licence=constants.LICENCE,
            notice=constants.NOTICE,
        ),
    )
    return Read(result, old, unread)


async def get_series(
    series_ids: list[str],
    start_year: int | None = None,
    end_year: int | None = None,
) -> DataResult:
    result, _, unread = await read(series_ids, start_year, end_year)
    if not result.series:
        problem = " ".join(result.warnings)
        if unread:
            raise UpstreamUnavailable(problem)
        raise NotFound(f"BLS returned no data. {problem}")
    return result


async def get_latest(series_ids: list[str]) -> DataResult:
    result = await get_series(series_ids)
    return result.model_copy(
        update={
            "series": [
                s.model_copy(update={"observations": s.observations[:1]})
                for s in result.series
            ]
        }
    )
