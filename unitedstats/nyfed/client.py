"""Calls to the New York Fed's Markets Data API. It needs no key."""

from datetime import UTC, date, datetime, timedelta
from functools import partial
from itertools import pairwise
from typing import Any

from unitedstats.core import cache
from unitedstats.core.errors import InvalidInput, NotFound, UpstreamError
from unitedstats.core.http import get_json
from unitedstats.core.models import Provenance
from unitedstats.core.shared import together
from unitedstats.nyfed import constants
from unitedstats.nyfed.constants import RATES, RateId
from unitedstats.nyfed.schemas import (
    DailyRate,
    Percentiles,
    RateData,
    RatesResult,
    TargetChange,
    TargetChangesResult,
)

Reply = tuple[list[dict[str, Any]], datetime, bool]


def resolve_request(
    rates: list[RateId], start_date: date | None, end_date: date | None
) -> tuple[list[RateId], date | None, date | None]:
    """The rates and dates to ask for. No dates means the newest value."""
    names = list(dict.fromkeys(rates))
    if not names:
        raise InvalidInput(f"Give at least one rate: {', '.join(RATES)}.")
    if start_date is None:
        if end_date is not None:
            raise InvalidInput("Give start_date too, or no dates for the newest value.")
        return names, None, None
    end = end_date or datetime.now(UTC).date()
    if start_date > end:
        raise InvalidInput("start_date is after end_date.")
    if ((end - start_date).days + 1) * len(names) > constants.MAX_RATE_DAYS:
        raise InvalidInput(
            f"Ask for at most {constants.MAX_RATE_DAYS // len(names)} days with "
            f"{len(names)} rate(s). For the history of the federal funds target, use "
            "nyfed_get_target_changes."
        )
    return names, start_date, end


def request_url(path: str, start: date | None, end: date | None) -> str:
    if start is None:
        return f"{constants.API}{path}/last/1.json"
    return f"{constants.API}{path}/search.json?startDate={start}&endDate={end}"


async def _fetch(path: str, start: date | None, end: date | None) -> Reply:
    url = request_url(path, start, end)
    hit = cache.get(url)
    if hit is not None:
        rows, queried_at = hit
        return rows, queried_at, True
    address, _, query = url.partition("?")
    params = dict(pair.split("=") for pair in query.split("&")) if query else {}
    payload = await get_json(address, params)
    rows = payload.get("refRates") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        raise UpstreamError("The New York Fed answered in an unexpected shape.")
    queried_at = datetime.now(UTC)
    cache.put(url, (rows, queried_at), constants.CACHE_SECONDS)
    return rows, queried_at, False


def _number(row: dict[str, Any], field: str) -> float | None:
    # The API writes "NA", or leaves the field out, where it publishes no value.
    value = row.get(field)
    return None if value in (None, "", "NA") else float(value)


def _observation(row: dict[str, Any], field: str) -> DailyRate | None:
    value = _number(row, field)
    if value is None:
        return None
    p1, p25, p75, p99 = (_number(row, f"percentPercentile{n}") for n in (1, 25, 75, 99))
    return DailyRate(
        date=row["effectiveDate"],
        value=value,
        target_low=_number(row, "targetRateFrom"),
        target_high=_number(row, "targetRateTo"),
        volume_billions=_number(row, "volumeInBillions"),
        percentiles=(
            None
            if p1 is None or p25 is None or p75 is None or p99 is None
            else Percentiles(p1=p1, p25=p25, p75=p75, p99=p99)
        ),
        revised=row.get("revisionIndicator") == "r",
        footnote=row.get("footnoteId"),
    )


def _citation(name: RateId, queried_at: datetime) -> str:
    rate = RATES[name]
    return (
        f"Federal Reserve Bank of New York, {rate.title} ({name}), "
        f"{constants.PAGES}{rate.page}, retrieved {queried_at:%Y-%m-%d}. "
        + constants.COPYRIGHT.format(year=queried_at.year)
    )


def _provenance(
    names: list[RateId], url: str, queried_at: datetime, cached: bool, limits: str
) -> Provenance:
    return Provenance(
        source="new-york-fed-markets-data-api",
        url=url,
        queried_at=queried_at,
        cached=cached,
        limits=limits,
        licence=constants.LICENCE,
        notice=constants.NOTICE.format(names=", ".join(names)),
    )


async def get_rates(
    rates: list[RateId], start_date: date | None = None, end_date: date | None = None
) -> RatesResult:
    names, start, end = resolve_request(rates, start_date, end_date)
    # The averages and the index share one address, so it is called once.
    paths = list(dict.fromkeys(RATES[name].path for name in names))
    replies = dict(
        zip(
            paths,
            await together([partial(_fetch, path, start, end) for path in paths]),
            strict=True,
        )
    )

    series, warnings = [], []
    for name in names:
        rate = RATES[name]
        rows, queried_at, _ = replies[rate.path]
        try:
            observations = [
                o for row in rows if (o := _observation(row, rate.field)) is not None
            ]
        except (KeyError, TypeError, ValueError) as exc:
            raise UpstreamError(
                "The New York Fed answered in an unexpected shape."
            ) from exc
        if start and start.isoformat() < rate.first_date:
            warnings.append(f"The API holds {name} from {rate.first_date} only.")
        if not observations:
            warnings.append(f"No {name} for those dates.")
            continue
        series.append(
            RateData(
                rate=name,
                title=rate.title,
                units=rate.units,
                observations=observations,
                citation=_citation(name, queried_at),
            )
        )
    if not series:
        raise NotFound(
            f"No {', '.join(names)} between {start} and {end}. There is no rate for "
            "weekends and holidays, and each day's rate comes out the next business "
            "day. " + " ".join(warnings)
        )
    warnings += constants.method_warnings(names, start, end)
    return RatesResult(
        rates=series,
        warnings=warnings,
        provenance=_provenance(
            names,
            " ".join(request_url(path, start, end) for path in replies),
            min(reply[1] for reply in replies.values()),
            all(reply[2] for reply in replies.values()),
            f"At most {constants.MAX_RATE_DAYS} calendar days times rates per call.",
        ),
    )


async def get_target_changes(
    start_date: date | None = None, end_date: date | None = None
) -> TargetChangesResult:
    first = date.fromisoformat(RATES["EFFR"].first_date)
    start = max(start_date or first, first)
    end = end_date or datetime.now(UTC).date()
    if start > end:
        raise InvalidInput(
            f"The dates must be in order, and the data starts on {first}."
        )
    # The days before `start` show whether the target changed on `start` itself.
    asked_from = start - timedelta(days=10)
    rows, queried_at, cached = await _fetch(RATES["EFFR"].path, asked_from, end)
    try:
        days = sorted(
            (row["effectiveDate"], row["targetRateFrom"], row.get("targetRateTo"))
            for row in rows
        )
        if not days:
            raise NotFound(f"No federal funds rate between {start} and {end}.")
        changes = [
            TargetChange(
                date=day,
                # The top of the range, or the single target.
                direction=(
                    "raised"
                    if (low if high is None else high)
                    > (old_low if old_high is None else old_high)
                    else "lowered"
                ),
                low=low,
                high=high,
                previous_low=old_low,
                previous_high=old_high,
            )
            for (_, old_low, old_high), (day, low, high) in pairwise(days)
            if (low, high) != (old_low, old_high) and day >= start.isoformat()
        ]
    except (KeyError, TypeError) as exc:
        raise UpstreamError(
            "The New York Fed answered in an unexpected shape."
        ) from exc
    return TargetChangesResult(
        changes=changes[::-1],
        current_low=days[-1][1],
        current_high=days[-1][2],
        covers_from=start.isoformat(),
        covers_to=days[-1][0],
        note=(
            "Computed by UnitedStats: the days on which the target published with the "
            "EFFR differs from the business day before. The Federal Open Market "
            "Committee (FOMC) sets the target. A meeting that left it unchanged does "
            "not appear. A new target takes effect the day after the FOMC decides it, "
            "and the EFFR of that day comes out the next business day. So for about two "
            "days after a decision, current_low and current_high are still the old "
            "target: look at covers_to."
        ),
        citation=_citation("EFFR", queried_at),
        provenance=_provenance(
            ["EFFR"],
            request_url(RATES["EFFR"].path, asked_from, end),
            queried_at,
            cached,
            f"The data starts on {first}.",
        ),
    )
