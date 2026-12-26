"""Reads counts of home loan applications from the HMDA Data Browser API.

The API needs no key. Each request is for one place and one year: it adds up several
states, and with several years it answers for the first one and says nothing of the rest.
"""

import re
from collections.abc import Sequence
from datetime import UTC, date, datetime
from difflib import get_close_matches
from functools import partial
from typing import Any, NamedTuple
from urllib.parse import quote

from unitedstats.census.county_business import BY_NAME, NAMES
from unitedstats.census.small_area import plain
from unitedstats.core import cache
from unitedstats.core.errors import (
    InvalidInput,
    NotFound,
    UpstreamError,
)
from unitedstats.core.http import get_json
from unitedstats.core.models import Provenance
from unitedstats.core.shared import together
from unitedstats.hmda.constants import (
    ACTIONS,
    BASE,
    FIRST_YEAR,
    GROUPS,
    LICENCE,
    MAX_REQUESTS,
    NATION,
    PAGE,
    PLACES,
    STATES,
    YEARS_TO_FINAL,
    Group,
)
from unitedstats.hmda.schemas import HomeLoansResult, HomeLoansRow

UNITS = "Applications and loans in units, amounts in U.S. dollars, rates in percent"
DENIALS = (
    "denial_rate is denied / (originated + approved_not_accepted + denied), the CFPB's "
    "own definition: it leaves out withdrawn and incomplete applications. Say so with "
    "the rate, and compute the rate of several rows from their counts, not from their "
    "rates."
)
SCOPE = (
    "Counts cover every home loan reported: first and second mortgages, home equity "
    "lines, rentals and apartment buildings. The CFPB's reports often use a narrower "
    "group, so their denial rates differ: 9.4 percent for home purchases in 2023, and "
    "15.0 here. Loans bought from other lenders and preapproval requests are left out."
)
REPORTERS = (
    "Not every lender reports: the smallest are exempt. The closed-end loans a year that "
    "make a lender report went from 25 to 100 in 2020 and back to 25 for 2023, when 653 "
    "more lenders reported. Part of a change between years can come from that."
)
AMOUNTS = (
    "originated_amount adds up loans that the public data round to the middle of a "
    "$10,000 band. It is not adjusted for inflation."
)
GAPS = (
    "A gap in denial rates between groups does not show discrimination, nor rule it "
    "out: these figures do not account for income, debt, credit score or the kind of "
    "loan. The rates here mix home purchases, refinancing and other loans."
)
PEOPLE = {
    "race": (
        "Race and ethnicity are separate questions, so White includes Hispanic white "
        "applicants. The API cannot cross the two."
    ),
    "ethnicity": (
        "Ethnicity and race are separate questions: Hispanic applicants can be of any "
        "race. The API cannot cross the two."
    ),
}
UNKNOWN = (
    "'Joint' is for co-applicants of different groups. The 'Not Available' row is large "
    "(applicants who did not say, and companies): do not drop it without saying so."
)
REFINANCING = (
    "The CFPB's reports add up both kinds of refinancing. 'Other purpose' has loans "
    "against the home for anything else."
)
FEW = 100


class Place(NamedTuple):
    name: str
    # How the API asks for it: "states", "counties", "msamds" or "" for the nation.
    kind: str = ""
    code: str = ""


class Request(NamedTuple):
    place: Place
    year: int
    by: Group | None

    @property
    def endpoint(self) -> str:
        return f"{BASE}{'' if self.place.kind else '/nationwide'}/aggregations"

    @property
    def params(self) -> dict[str, str]:
        params = {"years": str(self.year)}
        if self.place.kind:
            params[self.place.kind] = self.place.code
        params["actions_taken"] = ",".join(ACTIONS)
        if self.by:
            name, values = GROUPS[self.by]
            params[name] = ",".join(values)
        return params

    @property
    def url(self) -> str:
        query = "&".join(f"{k}={quote(v, safe=',')}" for k, v in self.params.items())
        return f"{self.endpoint}?{query}"


class Reply(NamedTuple):
    # Group ("" without one) -> action -> count and dollars. None: no such area.
    cells: dict[str, dict[str, tuple[int, float]]] | None
    retrieved_at: datetime


def parse(payload: dict[str, Any], by: Group | None) -> dict[str, Any]:
    name, values = GROUPS[by] if by else ("", {"": ""})
    cells: dict[str, dict[str, tuple[int, float]]] = {v: {} for v in values}
    try:
        for row in payload["aggregations"]:
            group = cells[row[name] if by else ""]
            group[row["actions_taken"]] = (int(row["count"]), float(row["sum"]))
    except (KeyError, TypeError, ValueError) as exc:
        raise UpstreamError("The HMDA API answered in an unexpected shape.") from exc
    # It writes a zero for what did not happen, so nothing may be missing.
    if any(group.keys() != ACTIONS.keys() for group in cells.values()):
        raise UpstreamError("The HMDA API left out part of the figures.")
    return cells


async def fetch(request: Request) -> tuple[Reply, bool]:
    async def read() -> Reply:
        cells = None
        try:
            payload = await get_json(request.endpoint, request.params)
            cells = parse(payload, request.by)
        except NotFound:
            # What it answers for a code that is not on its list of areas.
            if request.place.kind not in ("counties", "msamds"):
                raise
        except UpstreamError as exc:
            if request.year > newest_year():
                raise NotFound(
                    f"HMDA has no figures for {request.year} yet. Each year comes out "
                    "in June of the next."
                ) from exc
            raise
        return Reply(cells, datetime.now(UTC))

    return await cache.load(request.url, read, cache.KEEP_SECONDS)


def today() -> date:
    return datetime.now(UTC).date()


def newest_year() -> int:
    """Each year's figures come out in June of the next: 2025's on June 23, 2026."""
    return today().year - (1 if today().month >= 7 else 2)


def first_open_year() -> int:
    """The first year whose figures lenders can still correct."""
    return newest_year() + 2 - YEARS_TO_FINAL


def find_place(text: str) -> Place:
    name = " ".join(text.split())
    key = name.casefold().replace(".", "")
    if key in (
        "us",
        "usa",
        "united states",
        "nation",
        "nationwide",
        "the united states",
    ):
        return Place(NATION)
    # A bare code can be a county's: '48201' is Harris County, Texas.
    if key in NAMES:
        return Place(NAMES[key], "counties", key)
    if metro := re.fullmatch(r"(?:metro(?: area)? |msa |cbsa )?(\d{5})", key, re.ASCII):
        return Place(f"Metro area {metro[1]}", "msamds", metro[1])
    codes = {word.casefold(): c for c, full in PLACES.items() for word in (c, full)}
    if key in codes:
        return Place(PLACES[codes[key]], "states", codes[key])
    county, comma, state = (part.strip() for part in name.rpartition(","))
    code = codes.get(state.casefold().replace(".", ""))
    if comma and code:
        full = PLACES[code]
        for wanted in (county, f"{county} County", f"{county} Parish"):
            if fips := BY_NAME.get(plain(f"{wanted}, {full}")):
                return Place(NAMES[fips], "counties", fips)
        inside = [
            n.rpartition(",")[0] for n in NAMES.values() if n.endswith(f", {full}")
        ]
        close = get_close_matches(f"{county} County", inside, n=5)
        hint = f" Closest: {'; '.join(close)}." if close else ""
        raise NotFound(f"There is no county {county!r} in {full}.{hint}")
    raise InvalidInput(
        f"{name!r} is not a place this tool reads. Write a state ('TX'), a county "
        "('Harris County, Texas') or a metro area by its code ('metro 26420'), which "
        "fhfa_search_places finds by name."
    )


def resolve(
    places: list[str] | None,
    by: Group | None,
    start_year: int | None,
    end_year: int | None,
) -> list[Request]:
    """One request per place and year, the newest year of each place first."""
    last = end_year if end_year is not None else newest_year()
    first = start_year if start_year is not None else last
    if not FIRST_YEAR <= first <= last < today().year:
        raise InvalidInput(
            f"Years go from {FIRST_YEAR} to {newest_year()}, the first one before "
            "the last. Older HMDA data are at "
            "https://www.consumerfinance.gov/data-research/hmda/historic-data/."
        )
    chosen: list[Place] = []
    for text in places or [NATION]:
        if text.strip().casefold() == "all states":
            chosen += [Place(name, "states", code) for code, name in STATES.items()]
        else:
            chosen.append(find_place(text))
    chosen = list(dict.fromkeys(chosen))
    if len(chosen) * (last - first + 1) > MAX_REQUESTS:
        raise InvalidInput(
            f"{len(chosen)} places and {last - first + 1} years are too many for one "
            f"call. Places times years can be up to {MAX_REQUESTS}: 'all states' takes "
            "one year."
        )
    return [Request(p, year, by) for p in chosen for year in range(last, first - 1, -1)]


def _row(request: Request, group: str, cells: dict[str, tuple[int, float]]) -> Any:
    counts = {name: cells[action][0] for action, name in ACTIONS.items()}
    decided = sum(counts[k] for k in ("originated", "approved_not_accepted", "denied"))
    return HomeLoansRow(
        place=request.place.name,
        year=request.year,
        group=GROUPS[request.by][1][group] if request.by else None,
        applications=sum(counts.values()),
        originated_amount=cells["1"][1],
        denial_rate=100 * counts["denied"] / decided if decided else None,
        **counts,
    )


def notes(requests: Sequence[Request]) -> list[str]:
    """What applies to any answer to these requests."""
    by = requests[0].by
    years = sorted({r.year for r in requests})
    found = [DENIALS, SCOPE]
    if by in ("race", "ethnicity", "sex"):
        found += [GAPS, *([PEOPLE[by]] if by in PEOPLE else []), UNKNOWN]
    if by == "loan_purpose":
        found.append(REFINANCING)
    found.append(AMOUNTS)
    if len(years) > 1:
        found.append(REPORTERS)
    if open_years := [str(year) for year in years if year >= first_open_year()]:
        found.append(
            f"Not final yet: {', '.join(open_years)}. Lenders can correct a year for "
            "three years, and the figures are updated each June."
        )
    return found


def _absent(requests: list[Request]) -> str:
    names: dict[str, list[str]] = {}
    for request in requests:
        names.setdefault(request.place.name, []).append(str(request.year))
    text = "; ".join(f"{name} ({', '.join(years)})" for name, years in names.items())
    text = f"HMDA has no applications for: {text}. That is no data, not a zero."
    if any(r.place.kind == "msamds" for r in requests):
        text += (
            " The largest metro areas are split into divisions with codes of their own "
            "(Los Angeles is 31084 and 11244, not 31080), and codes change over time."
        )
    if any(r.place.name.endswith(", Connecticut") for r in requests):
        text += (
            " The API has Connecticut's counties up to 2023 only, and not the planning "
            "regions that replaced them. Use the state."
        )
    return text


async def get_home_loans(
    places: list[str] | None,
    by: Group | None,
    start_year: int | None,
    end_year: int | None,
) -> HomeLoansResult:
    requests = resolve(places, by, start_year, end_year)
    replies = await together([partial(fetch, request) for request in requests])
    rows: list[HomeLoansRow] = []
    absent = []
    for request, (reply, _) in zip(requests, replies, strict=True):
        found = [_row(request, g, cells) for g, cells in (reply.cells or {}).items()]
        # An area the API does not have that year gets zeros in every line.
        if any(row.applications for row in found):
            rows += found
        else:
            absent.append(request)
    if not rows:
        raise NotFound(_absent(absent))
    warnings = notes(requests)
    if absent:
        warnings.append(_absent(absent))
    if any(0 < r.applications - r.withdrawn - r.incomplete < FEW for r in rows):
        warnings.append(
            f"Some rates come from fewer than {FEW} decisions, where a few applications "
            "move them a lot."
        )
    years = sorted({row.year for row in rows})
    when = max(reply.retrieved_at for reply, _ in replies)
    return HomeLoansResult(
        rows=rows,
        units=UNITS,
        citation=(
            "Federal Financial Institutions Examination Council and Consumer Financial "
            "Protection Bureau, Home Mortgage Disclosure Act data, HMDA Data Browser, "
            f"{PAGE}, applications of {years[0]}"
            + (f" to {years[-1]}" if len(years) > 1 else "")
            + f", retrieved {when:%Y-%m-%d}."
        ),
        warnings=warnings,
        provenance=Provenance(
            source="hmda-data-browser-api",
            url=requests[0].url,
            queried_at=when,
            cached=all(cached for _, cached in replies),
            limits=(
                f"One request per place and year: {len(requests)} in all, and `url` is "
                "the first."
                if len(requests) > 1
                else None
            ),
            licence=LICENCE,
        ),
    )
