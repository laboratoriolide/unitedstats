"""Calls to the BLS Public Data API.

With BLS_API_KEY set the registered v2 endpoint is used; otherwise v1.
"""

import os
import re
from collections import Counter
from datetime import UTC, datetime
from typing import Any

from unitedstats.bls import constants
from unitedstats.bls.catalogue import describe
from unitedstats.bls.schemas import DataResult, Observation, SeriesData
from unitedstats.core import cache
from unitedstats.core.errors import (
    InvalidInput,
    NotFound,
    UpstreamError,
    UpstreamUnavailable,
)
from unitedstats.core.http import post_json
from unitedstats.core.models import Provenance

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


def _warnings(messages: list[str], returned: set[str]) -> list[str]:
    """BLS's messages, with one line per empty year instead of one per series."""
    kept = []
    empty: Counter[str] = Counter()
    for message in messages:
        match = NO_DATA.fullmatch(message.strip())
        # "Catalog data" messages are about titles, not about the values.
        if "Catalog" in message or (match and match[1] not in returned):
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
    return ids, start, end


async def get_series(
    series_ids: list[str],
    start_year: int | None = None,
    end_year: int | None = None,
) -> DataResult:
    key = os.environ.get("BLS_API_KEY")
    tier = constants.V2 if key else constants.V1
    ids, start, end = resolve_request(series_ids, start_year, end_year, tier)
    cache_key = f"{tier.url}|{','.join(ids)}|{start}|{end}"
    hit: DataResult | None = cache.get(cache_key)
    if hit is not None:
        return hit.model_copy(
            update={"provenance": hit.provenance.model_copy(update={"cached": True})}
        )

    body: dict[str, Any] = {
        "seriesid": ids,
        "startyear": str(start),
        "endyear": str(end),
    }
    if key:
        body["registrationkey"] = key
    payload = await post_json(tier.url, body)
    queried_at = datetime.now(UTC)

    messages = [str(m) for m in payload.get("message") or []]
    if payload.get("status") != "REQUEST_SUCCEEDED":
        detail = " ".join(messages) or str(payload.get("status"))
        raise UpstreamUnavailable(f"BLS did not process the request: {detail}")
    try:
        raw = {s["seriesID"]: s["data"] for s in payload["Results"]["series"]}
    except (KeyError, TypeError) as exc:
        raise UpstreamError("BLS answered in an unexpected shape.") from exc

    series = []
    for series_id in ids:
        if not raw.get(series_id):
            continue
        known = describe(series_id)
        label = f"{known.title}, " if known else ""
        if known and known.seasonally_adjusted is not None:
            adjusted = "" if known.seasonally_adjusted else "not "
            label += f"{adjusted}seasonally adjusted, "
        series.append(
            SeriesData(
                series_id=series_id,
                title=known.title if known else None,
                units=known.units if known else None,
                seasonally_adjusted=known.seasonally_adjusted if known else None,
                observations=[parse_observation(row) for row in raw[series_id]],
                citation=(
                    f"U.S. Bureau of Labor Statistics, {label}series {series_id}, "
                    f"{constants.SERIES_PAGE}{series_id}, "
                    f"retrieved {queried_at:%Y-%m-%d}."
                ),
            )
        )
    missing = [s for s in ids if not raw.get(s)]
    if not series:
        raise NotFound(
            f"BLS returned no data for {', '.join(missing)} in {start}-{end}. "
            + " ".join(messages)
        )

    result = DataResult(
        series=series,
        warnings=_warnings(messages, {s.series_id for s in series})
        + [f"No data for {s} in {start}-{end}." for s in missing],
        provenance=Provenance(
            source="bls-public-data-api",
            url=tier.url,
            queried_at=queried_at,
            cached=False,
            limits=(
                f"{tier.queries_per_day} BLS queries per day, shared by everyone "
                "using this server."
            ),
            licence=constants.LICENCE,
            notice=constants.NOTICE,
        ),
    )
    cache.put(cache_key, result, constants.CACHE_SECONDS)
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
