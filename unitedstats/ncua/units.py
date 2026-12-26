"""Totals of the federally insured credit unions, and a search of single ones."""

import re

from unitedstats.core.errors import InvalidInput, NotFound
from unitedstats.fdic.client import check_order, check_quarter
from unitedstats.fdic.constants import STATES
from unitedstats.ncua import constants, files, schemas
from unitedstats.ncua.constants import MEASURES, NATION, Frequency

FEDERAL, STATE_INSURED, UNINSURED = constants.KINDS.values()
# Words that most names have, and NCUA often leaves out.
COMMON = {"federal", "credit", "union", "fcu", "cu", "the"}

NET_INCOME = (
    "Net income since January 1 grows through the year: compare it only with the same "
    "quarter of another year. NCUA's summaries give it at an annual rate."
)
IN_THE_STATE = (
    "A state's total covers the credit unions NCUA counts there, with all their "
    "members and business elsewhere. All of Navy Federal, the largest, is in Virginia's."
)
STATE_BREAK = (
    "Up to 2022-Q1 a credit union counts in the state of its address, and from "
    f"{constants.CHARTER_STATE_FROM} in the state NCUA records for its charter. A few "
    "moved, such as Wright Patman Congressional from DC to Virginia, with no real change."
)
LOANS_BREAK = (
    f"From {constants.NEW_LOANS_FROM} loans include those to other credit unions, which "
    "were investments before."
)
AS_PUBLISHED = (
    "NCUA does not update these files, but its later summaries revise past quarters. "
    "Members in 2025-Q3 are 145.0 million here, and 144.7 million in the summary for "
    "2026-Q3. A change over time can therefore differ a little from the one NCUA gives."
)
NOMINAL = "Dollars of each quarter, not adjusted for inflation."


def resolve_places(places: list[str]) -> list[str]:
    """Names of states. "all states" stands for all 54 places."""
    by_name = {code.casefold(): name for code, name in STATES.items()}
    by_name |= {name.casefold(): name for name in (*STATES.values(), NATION)}
    by_name |= {"us": NATION, "u.s. virgin islands": STATES["VI"]}
    names: list[str] = []
    for place in places:
        key = " ".join(place.casefold().split())
        if key == "all states":
            names += STATES.values()
        elif key in by_name:
            names.append(by_name[key])
        else:
            raise InvalidInput(
                f"{place!r} is not a place in these files. Give a state's name or postal "
                f"code, Puerto Rico, Guam, Virgin Islands, {NATION!r} or 'all states'."
            )
    return list(dict.fromkeys(names))


def check_span(start: str | None, end: str | None) -> tuple[str | None, str | None]:
    """Two quarters. A year stands for its first or its last one."""
    first = check_quarter(f"{start}-Q1" if start and "-" not in start else start)
    last = check_quarter(f"{end}-Q4" if end and "-" not in end else end)
    check_order(first, last)
    if first and first < constants.FIRST_QUARTER:
        raise InvalidInput(f"These figures start in {constants.FIRST_QUARTER}.")
    return first, last


def default_count(first: str | None, names: list[str]) -> int:
    """How many quarters to read, the newest ones."""
    if first:
        return constants.MAX_QUARTERS
    return constants.DEFAULT_QUARTERS if len(names) <= constants.FEW_PLACES else 1


def total(place: str, quarter: files.Quarter) -> schemas.TotalsRow | None:
    """The federally insured credit unions of a place, or nothing if it has none."""
    inside = [
        one
        for one in quarter.credit_unions
        if one.kind != UNINSURED and place in (NATION, STATES.get(one.state))
    ]
    if not inside:
        return None
    sums = {name: sum(getattr(one, name) or 0 for one in inside) for name in MEASURES}
    pace = 4 / int(quarter.quarter[-1])
    return schemas.TotalsRow(
        place=place,
        quarter=quarter.quarter,
        credit_unions=len(inside),
        federal=sum(one.kind == FEDERAL for one in inside),
        state_chartered=sum(one.kind == STATE_INSURED for one in inside),
        **sums,
        net_income_annual_rate=round(sums["net_income_year_to_date"] * pace),
    )


async def get_totals(
    places: list[str] | None = None,
    frequency: Frequency = "quarter",
    start: str | None = None,
    end: str | None = None,
) -> schemas.TotalsResult:
    names = resolve_places(places or [NATION])
    first, last = check_span(start, end)
    known = list(await files.links())
    ending = "Q4" if frequency == "year" else ""
    quarters = [
        quarter
        for quarter in sorted(known, reverse=True)
        if (first or "") <= quarter <= (last or "9999") and quarter.endswith(ending)
    ]
    if not first:
        quarters = quarters[: default_count(first, names)]
    if not quarters:
        raise NotFound(
            f"NCUA has no file for those dates. The files go from {min(known)} to "
            f"{max(known)}, and a year has figures once its fourth quarter is out."
        )
    size = len(quarters) * len(names)
    if len(quarters) > constants.MAX_QUARTERS or size > constants.MAX_ROWS:
        raise InvalidInput(
            f"That is {len(quarters)} quarters and {size} rows. The limits per call are "
            f"{constants.MAX_QUARTERS} quarters and {constants.MAX_ROWS} rows. Ask for "
            "fewer, or for frequency='year'."
        )
    read = await files.load(quarters)
    rows, gaps = [], []
    for quarter in read:
        found = {name: total(name, quarter) for name in names}
        rows += sorted((r for r in found.values() if r), key=lambda row: -row.assets)
        gaps += [f"{n}, {quarter.quarter}" for n, r in found.items() if r is None]

    others = sum(one.kind == UNINSURED for one in read[0].credit_unions)
    warnings = [
        (
            "Only federally insured credit unions, as in NCUA's own summaries. The file "
            f"for {read[0].quarter} also has {others} in the whole country with a state "
            "charter and no federal insurance, which these totals leave out."
        ),
        NET_INCOME,
        NOMINAL,
    ]
    # No figure was blank when this was written, and a total must not hide one.
    gaps += [
        f"{one.name}, {quarter.quarter} (a figure is blank)"
        for quarter in read
        for one in quarter.credit_unions
        if one.kind != UNINSURED and None in one
    ]
    if gaps:
        warnings.append(f"Missing in the totals: {'; '.join(gaps[:20])}.")
    oldest = quarters[-1]
    if names != [NATION]:
        warnings.append(IN_THE_STATE)
        if oldest < constants.CHARTER_STATE_FROM <= quarters[0]:
            warnings.append(STATE_BREAK)
    if oldest < constants.NEW_LOANS_FROM <= quarters[0]:
        warnings.append(LOANS_BREAK)
    if quarters != [max(known)]:
        warnings.append(AS_PUBLISHED)
    return schemas.TotalsResult(
        rows=rows,
        citation=files.cite(read),
        warnings=warnings,
        provenance=files.provenance(read),
    )


def _words(text: str) -> list[str]:
    text = re.sub("['\N{RIGHT SINGLE QUOTATION MARK}]", "", text.casefold())
    return "".join(c if c.isalnum() else " " for c in text).split()


def _matches(words: list[str], one: files.CreditUnion) -> bool:
    """Whether a name has all the words, or the same letters: 'Golden1'."""
    wanted = [word for word in words if word not in COMMON] or words
    joined = "".join(wanted)
    for name in (one.name, *one.other_names):
        found = _words(name)
        if set(wanted) <= set(found) or (len(joined) > 4 and joined in "".join(found)):
            return True
    return False


async def search(
    name: str | None = None,
    state: str | None = None,
    quarter: str | None = None,
    limit: int = 10,
) -> schemas.SearchResult:
    if not 1 <= limit <= constants.MAX_FOUND:
        raise InvalidInput(f"limit goes from 1 to {constants.MAX_FOUND}.")
    words = _words(name or "")
    if name is not None and not words:
        raise InvalidInput("Give a name with letters or numbers, or leave it out.")
    places = resolve_places([state or NATION])
    asked = check_quarter(quarter)
    known = await files.links()
    chosen = asked or max(known)
    if chosen not in known:
        raise NotFound(
            f"NCUA has no file for {chosen}. The files go from {min(known)} to "
            f"{max(known)}."
        )
    [read] = await files.load([chosen])
    here = [
        one
        for one in read.credit_unions
        if (NATION in places or STATES.get(one.state) in places)
        and (not words or words == [str(one.charter)] or _matches(words, one))
    ]
    if not here:
        raise NotFound(
            f"No credit union matches in {chosen}. NCUA uses the legal name, and has the "
            "trade names since 2013. One that merged is only in older quarters."
        )
    here.sort(key=lambda one: -(one.assets or 0))
    warnings = [NET_INCOME]
    if any(one.kind == UNINSURED for one in here[:limit]):
        warnings.append(
            "Some of these have no federal insurance, and NCUA's totals leave them out. "
            "See `kind`."
        )
    return schemas.SearchResult(
        quarter=chosen,
        total=len(here),
        credit_unions=[
            schemas.CreditUnionRow(
                **one._replace(state=STATES.get(one.state, one.state))._asdict()
            )
            for one in here[:limit]
        ],
        citation=files.cite([read]),
        warnings=warnings,
        provenance=files.provenance([read]),
    )
