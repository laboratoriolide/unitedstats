"""Requests to the award search of USAspending.gov, and the checks before them."""

import json
from datetime import UTC, date, datetime
from typing import Any, NamedTuple

from unitedstats.core import cache
from unitedstats.core.errors import InvalidInput, NotFound, UpstreamError
from unitedstats.core.http import post_json
from unitedstats.core.models import Provenance
from unitedstats.usaspending import places
from unitedstats.usaspending.constants import (
    API,
    CACHE_SECONDS,
    DEFENSE,
    DEFENSE_LAG_DAYS,
    FIRST_YEAR,
    FLOOD_YEARS,
    KINDS,
    LICENCE,
    PAGE,
    PAGE_SIZE,
    TIMEOUT,
    AwardType,
    Frequency,
    Location,
    RankBy,
)
from unitedstats.usaspending.schemas import (
    RankResult,
    RankRow,
    SpendingResult,
    SpendingRow,
)

# With no years a tool returns this many.
DEFAULT_YEARS = {"fiscal_year": 10, "quarter": 3, "month": 2}
UNITS = "U.S. dollars of each year, not adjusted for inflation"
OBLIGATIONS = (
    "These are obligations: amounts the agencies committed to pay, less amounts they "
    "cancelled. They are not outlays, so do not add them to or compare them with the "
    "federal budget. A negative figure means more was cancelled than committed."
)
# Medicare is $88 billion of North Dakota's fiscal 2025 and $182 billion of Minnesota's
# (assistance listings 93.770, 93.773 and 93.774).
MEDICARE = (
    "Medicare, which is in direct payments, is recorded in a few states, such as "
    "Minnesota and North Dakota, far beyond what their residents receive. Do not "
    "present direct payments, or a total that includes them, as money per state's "
    "residents. Contracts and grants avoid it."
)
# The API's code sums original_loan_subsidy_cost for loans and federal_action_obligation
# for the rest, in rankings too: search/delta_models/dataframes/transaction_search.py in
# github.com/fedspendingtransparency/usaspending-api, read 2026-12-24.
LOANS = (
    "Loan amounts are what the loans are expected to cost the government, not the "
    "amount lent."
)
# scripts/live_check_usaspending.py prints both, 2026-12-25: the yearly totals put $141
# million of actions with grant codes under loans.
TWO_SORTINGS = (
    "USAspending sorts awards into types in one way here and in another in "
    "usaspending_get_awards, so the totals of a type differ: for loans of fiscal 2025, "
    "$360 million here and $501 million there. For grants and direct payments the gap "
    "was under 0.1%. Do not mix the two in one comparison."
)
PLACES = {
    "place_of_performance": (
        "Places are where the work or benefit takes place. The recipient can be "
        "elsewhere. Pass location='recipient' for where the recipient is."
    ),
    "recipient": (
        "Places are where the direct recipient is, which can differ from where the "
        "money is used. Pass location='place_of_performance' for that."
    ),
}


class Request(NamedTuple):
    path: str
    body: dict[str, Any]
    scope: str

    @property
    def url(self) -> str:
        return API + self.path


class Reply(NamedTuple):
    rows: list[dict[str, Any]]
    provenance: Provenance


def today() -> date:
    return datetime.now(UTC).date()


def fiscal_year(day: date) -> int:
    """The fiscal year of October 2026 is 2027."""
    return day.year + (day.month >= 10)


def _check_year(year: int) -> int:
    current = fiscal_year(today())
    if not FIRST_YEAR <= year <= current:
        raise InvalidInput(
            f"There is no fiscal year {year} here. Use {FIRST_YEAR} to {current}."
        )
    return year


def _filters(
    first: int,
    last: int,
    agency: str | None,
    state: str | None,
    country: str | None,
    location: Location,
) -> tuple[dict[str, Any], str]:
    """The API's filters, and the same in words."""
    end = min(date(last, 9, 30), today())
    filters: dict[str, Any] = {
        "time_period": [{"start_date": f"{first - 1}-10-01", "end_date": str(end)}]
    }
    words = "All federal awards"
    if agency is not None:
        found = places.agency(agency)
        filters["agencies"] = [
            {"type": "awarding", "tier": "toptier", "name": found.name}
        ]
        words = f"Awards made by the {found.name}"
    if state is not None and country is not None:
        raise InvalidInput("Give a state or a country, not both.")
    if state is not None or country is not None:
        if state is not None:
            place = places.state(state)
            where = {"country": "USA", "state": place.code}
        else:
            place = places.country(country or "")
            where = {"country": place.code}
        if location == "recipient":
            filters["recipient_locations"] = [where]
            words += f" to recipients located in {place.name}"
        else:
            filters["place_of_performance_locations"] = [where]
            words += f" performed in {place.name}"
    return filters, words


def resolve_spending(
    agency: str | None,
    state: str | None,
    country: str | None,
    location: Location,
    frequency: Frequency,
    start_year: int | None,
    end_year: int | None,
) -> Request:
    last = _check_year(fiscal_year(today()) if end_year is None else end_year)
    if start_year is None:
        first = max(FIRST_YEAR, last - DEFAULT_YEARS[frequency] + 1)
    else:
        first = _check_year(start_year)
    if first > last:
        raise InvalidInput(f"start_year, {first}, is after end_year, {last}.")
    filters, scope = _filters(first, last, agency, state, country, location)
    return Request(
        "spending_over_time/", {"group": frequency, "filters": filters}, scope
    )


def resolve_rank(
    by: RankBy,
    fiscal_year_: int | None,
    agency: str | None,
    state: str | None,
    country: str | None,
    location: Location,
    award_type: AwardType | None,
    limit: int,
) -> tuple[Request, int]:
    if not 1 <= limit <= PAGE_SIZE:
        raise InvalidInput(f"limit goes from 1 to {PAGE_SIZE}.")
    if by == "agency" and agency is not None:
        raise InvalidInput("Leave out agency to rank agencies.")
    if by != "agency" and (state is not None or country is not None):
        raise InvalidInput(f"Leave out state and country to rank by {by}.")
    year = _check_year(
        fiscal_year(today()) - 1 if fiscal_year_ is None else fiscal_year_
    )
    filters, scope = _filters(year, year, agency, state, country, location)
    if award_type is not None:
        filters["award_type_codes"] = list(KINDS[award_type].codes)
        scope += f", {award_type.replace('_', ' ')} only"
    if by == "agency":
        return Request(
            "spending_by_category/awarding_agency/",
            {"filters": filters, "limit": PAGE_SIZE, "page": 1},
            scope,
        ), year
    layer = "recipient_location" if location == "recipient" else location
    where = "recipient's" if location == "recipient" else "place of performance's"
    return Request(
        "spending_by_geography/",
        {"scope": layer, "geo_layer": by, "filters": filters},
        f"{scope}, by the {where} {by}",
    ), year


async def _fetch(request: Request) -> Reply:
    key = request.url + json.dumps(request.body, sort_keys=True)
    hit: Reply | None = cache.get(key)
    if hit is not None:
        return Reply(hit.rows, hit.provenance.model_copy(update={"cached": True}))
    payload = await post_json(request.url, request.body, TIMEOUT)
    try:
        rows = list(payload["results"])
        if payload.get("page_metadata", {}).get("hasNext"):
            raise UpstreamError("USAspending sent only part of the list.")
    except (AttributeError, KeyError, TypeError) as exc:
        raise UpstreamError("USAspending answered in an unexpected shape.") from exc
    reply = Reply(
        rows,
        Provenance(
            source="usaspending-api",
            url=request.url,
            queried_at=datetime.now(UTC),
            cached=False,
            licence=LICENCE,
        ),
    )
    cache.put(key, reply, CACHE_SECONDS)
    return reply


def _cite(what: str, request: Request, provenance: Provenance) -> str:
    return (
        f"U.S. Department of the Treasury, USAspending.gov, award obligations {what}. "
        f"{request.scope}. {PAGE}, retrieved {provenance.queried_at:%Y-%m-%d}."
    )


def _warnings(
    first: int,
    last: int,
    agency: str | None,
    location: Location | None,
    counts_other: bool,
) -> list[str]:
    warnings = [OBLIGATIONS]
    if location:
        warnings.append(PLACES[location])
    code = places.agency(agency).code if agency else None
    end = date(last, 9, 30)
    if (today() - end).days < DEFENSE_LAG_DAYS and code in (None, *DEFENSE):
        warnings.append(
            "Defense Department and Army Corps of Engineers contracts appear 90 days "
            "late, so the last three months are too low. Do not call that a drop."
        )
    years = [str(y) for y in FLOOD_YEARS if first <= y <= last]
    if years and counts_other and code in (None, "DHS"):
        warnings.append(
            f"'Other' includes flood insurance in fiscal {', '.join(years)}, up to $1.3 "
            "trillion a year. It inflates the total: do not compare it with other years. "
            "Use contracts and grants, or say so."
        )
    return warnings


def spending_warnings(
    request: Request,
    agency: str | None,
    state: str | None,
    country: str | None,
    location: Location,
) -> list[str]:
    """What the arguments alone tell about the figures. The scripts give it too."""
    period = request.body["filters"]["time_period"][0]
    first = int(period["start_date"][:4]) + 1
    last = fiscal_year(date.fromisoformat(period["end_date"]))
    located = state is not None or country is not None
    warnings = _warnings(first, last, agency, location if located else None, True)
    return [*warnings, MEDICARE] if state is not None else warnings


def rank_warnings(
    by: RankBy,
    year: int,
    agency: str | None,
    state: str | None,
    country: str | None,
    location: Location,
    award_type: AwardType | None,
) -> list[str]:
    located = by != "agency" or state is not None or country is not None
    warnings = _warnings(
        year,
        year,
        agency,
        location if located else None,
        award_type in (None, "other"),
    )
    by_state = by == "state" or state is not None
    if by_state and award_type in (None, "direct_payments"):
        warnings.append(MEDICARE)
    if award_type == "loans":
        warnings.append(LOANS)
    if award_type is not None:
        warnings.append(TWO_SORTINGS)
    if by != "agency":
        warnings.append(
            f"Awards without a {by} on record are not in the ranking or its total."
        )
    return warnings


def _period(row: dict[str, str]) -> tuple[str, date]:
    """The label of a period, and the first day after it."""
    year = int(row["fiscal_year"])
    if "month" in row:
        # Fiscal month 1 is October of the year before.
        index = (year - 1) * 12 + 9 + int(row["month"]) - 1
        label = f"{index // 12}-{index % 12 + 1:02d}"
        return label, date((index + 1) // 12, (index + 1) % 12 + 1, 1)
    if "quarter" in row:
        quarter = int(row["quarter"])
        return f"FY{year} Q{quarter}", date(year, 3 * quarter - 2, 1)
    return f"FY{year}", date(year, 10, 1)


async def get_spending(
    agency: str | None,
    state: str | None,
    country: str | None,
    location: Location,
    frequency: Frequency,
    start_year: int | None,
    end_year: int | None,
) -> SpendingResult:
    request = resolve_spending(
        agency, state, country, location, frequency, start_year, end_year
    )
    raw, provenance = await _fetch(request)
    rows = []
    try:
        for item in raw:
            label, after = _period(item["time_period"])
            parts = {name: float(item[kind.field]) for name, kind in KINDS.items()}
            rows.append(
                SpendingRow(
                    period=label,
                    complete=after <= today(),
                    total=float(item["aggregated_amount"]),
                    **parts,
                )
            )
    except (KeyError, TypeError, ValueError) as exc:
        raise UpstreamError("USAspending answered in an unexpected shape.") from exc
    if not rows:
        raise NotFound(f"No awards found. {request.scope}.")
    rows.reverse()
    warnings = spending_warnings(request, agency, state, country, location)
    unfinished = [row.period for row in rows if not row.complete]
    if unfinished:
        warnings.append(
            f"{', '.join(unfinished)} is not over. Do not compare it with a full period."
        )
    return SpendingResult(
        rows=rows,
        scope=request.scope,
        units=UNITS,
        citation=_cite(f"{rows[-1].period} to {rows[0].period}", request, provenance),
        warnings=warnings,
        provenance=provenance,
    )


async def rank(
    by: RankBy,
    fiscal_year_: int | None,
    agency: str | None,
    state: str | None,
    country: str | None,
    location: Location,
    award_type: AwardType | None,
    limit: int,
) -> RankResult:
    request, year = resolve_rank(
        by, fiscal_year_, agency, state, country, location, award_type, limit
    )
    raw, provenance = await _fetch(request)
    code, name, amount = (
        ("code", "name", "amount")
        if by == "agency"
        else ("shape_code", "display_name", "aggregated_amount")
    )
    try:
        named = [
            (float(row[amount]), str(row[code]), str(row[name]))
            for row in raw
            if row[code]
        ]
        unnamed = sum(float(row[amount]) for row in raw if not row[code])
    except (KeyError, TypeError, ValueError) as exc:
        raise UpstreamError("USAspending answered in an unexpected shape.") from exc
    if not named:
        raise NotFound(f"No awards found in fiscal {year}. {request.scope}.")
    named.sort(key=lambda row: (-row[0], row[1]))
    warnings = rank_warnings(by, year, agency, state, country, location, award_type)
    if unnamed:
        warnings.append(
            f"The total includes {unnamed:,.0f} dollars with no {by} given."
        )
    if fiscal_year(today()) == year:
        warnings.append(f"Fiscal {year} is not over.")
    return RankResult(
        fiscal_year=year,
        total=sum(row[0] for row in named) + unnamed,
        count=len(named),
        rows=[
            RankRow(rank=i, name=row[2], code=row[1], amount=row[0])
            for i, row in enumerate(named[:limit], start=1)
        ],
        scope=request.scope,
        units=UNITS,
        citation=_cite(f"by {by}, fiscal year {year}", request, provenance),
        warnings=warnings,
        provenance=provenance,
    )
