"""All banks together: totals, failures, and deposits by place."""

from datetime import UTC, date, datetime
from difflib import get_close_matches

from unitedstats.core.errors import InvalidInput, NotFound, UpstreamError
from unitedstats.fdic import constants
from unitedstats.fdic.client import (
    Request,
    Row,
    between,
    both,
    check_order,
    check_quarter,
    check_state,
    check_year,
    cite,
    fetch,
    iso_date,
    number,
    quarter_day,
    quarter_of,
    text,
    whole,
)
from unitedstats.fdic.constants import Frequency
from unitedstats.fdic.schemas import (
    Failure,
    FailuresResult,
    FailureYear,
    IndustryResult,
    IndustryRow,
    LocalBank,
    LocalDepositsResult,
)

# Without dates, periods given.
DEFAULT_PERIODS: dict[Frequency, int] = {"quarter": 8, "year": 10}
MAX_LISTED = 500
NOMINAL = "Dollars of each date, not adjusted for inflation."
FAILURES_WARNINGS = [
    (
        "Losses are estimates that FDIC revises until it has sold what the banks owned. "
        "A null loss, asset or deposit figure means FDIC gives none, or not for every "
        "bank of the year. It does not mean zero."
    ),
    (
        "Counts are from FDIC's list as loaded on the day in the citation, which can "
        "miss a failure of the last few weeks."
    ),
]
DEPOSITS_UNITS = f"{constants.THOUSANDS}. Shares in percent"
DEPOSITS_WARNINGS = [
    (
        "Banks choose the office where they book deposits. Large accounts, online banks "
        "and card companies can put deposits from all over the country in one office, so "
        "a total is not what local people have saved."
    ),
    "Credit unions are not included.",
]
HEAD_OFFICE = (
    "A bank counts, with all its business, in the state of its head office. For "
    "deposits held in a state, use fdic_get_local_deposits."
)


def resolve_industry(
    frequency: Frequency, state: str | None, start: str | None, end: str | None
) -> tuple[Request, str | None]:
    """The request, and the state's code."""
    code = check_state(state)
    if frequency == "quarter":
        start, end = check_quarter(start), check_quarter(end)
        check_order(start, end)
        period = (
            between("REPDTE", start and quarter_day(start), end and quarter_day(end))
            if start or end
            else None
        )
        filters = both(constants.INSURED, f"STALP:{code}" if code else None, period)
        return Request(constants.INDUSTRY, filters, group_by="REPDTE"), code
    start, end = check_year(start), check_year(end)
    check_order(start, end)
    period = between("YEAR", start, end) if start or end else None
    # CB is commercial banks. USA is every state and territory.
    filters = both("CB_SI:CB", f"STALP:{code or 'USA'}", period)
    return Request(constants.HISTORY, filters), code


def _quarter(row: Row) -> IndustryRow:
    return IndustryRow(
        period=quarter_of(row["REPDTE"]),
        institutions=row["count"],
        branches=None,
        assets=number(row, "sum_ASSET"),
        deposits=number(row, "sum_DEP"),
        domestic_deposits=number(row, "sum_DEPDOM"),
        net_loans=number(row, "sum_LNLSNET"),
        equity=number(row, "sum_EQ"),
        net_income=number(row, "sum_NETINCQ"),
        net_income_year_to_date=number(row, "sum_NETINC"),
    )


def _year(row: Row) -> IndustryRow:
    return IndustryRow(
        period=str(row["YEAR"]),
        institutions=whole(row, "BANKS") or 0,
        # FDIC has no count of branches for 1934 and writes 0.
        branches=None if str(row["YEAR"]) == "1934" else whole(row, "BRANCHES"),
        # It also writes 0 for amounts it does not have, such as equity before 1984.
        assets=number(row, "ASSET") or None,
        deposits=number(row, "DEP") or None,
        domestic_deposits=None,
        net_loans=number(row, "LNLSNET") or None,
        equity=number(row, "EQ") or None,
        net_income=number(row, "NETINC") or None,
        net_income_year_to_date=None,
    )


def industry_warnings(frequency: Frequency, state: str | None) -> list[str]:
    if frequency == "quarter":
        first = (
            "Added up from the banks' reports as FDIC has them now. A total can differ "
            "slightly from the one its Quarterly Banking Profile printed, because banks "
            "correct their reports."
        )
    else:
        first = (
            "Commercial banks only. For all insured institutions, use frequency quarter: "
            "a Q4 row has the year's net income in net_income_year_to_date. Do not mix "
            "the two in one comparison."
        )
    return [first, *([HEAD_OFFICE] if state else []), NOMINAL]


async def get_industry(
    frequency: Frequency, state: str | None, start: str | None, end: str | None
) -> IndustryResult:
    request, code = resolve_industry(frequency, state, start, end)
    reply = await fetch(request)
    build = _quarter if frequency == "quarter" else _year
    rows = sorted(map(build, reply.rows), key=lambda r: r.period, reverse=True)
    if start is None and end is None:
        rows = rows[: DEFAULT_PERIODS[frequency]]
    if not rows:
        first = (
            constants.FIRST_QUARTER if frequency == "quarter" else constants.FIRST_YEAR
        )
        raise NotFound(f"FDIC has no totals for that period. They start in {first}.")
    if frequency == "quarter":
        coverage = "All FDIC-insured commercial banks and savings institutions"
    else:
        coverage = "FDIC-insured commercial banks, without savings institutions"
    if code:
        coverage += f", with head office in {constants.STATES[code]}"
    return IndustryResult(
        coverage=coverage,
        rows=rows,
        units=constants.THOUSANDS,
        citation=cite(request.dataset, f"data through {rows[0].period}", reply),
        warnings=industry_warnings(frequency, code),
        provenance=reply.provenance,
    )


def this_year() -> int:
    return datetime.now(UTC).year


def resolve_failures(
    start_year: int | None,
    end_year: int | None,
    state: str | None,
    include_assistance: bool,
) -> tuple[Request, int, int]:
    """The request, and the first and last year."""
    last = this_year() if end_year is None else end_year
    first = max(last - 9, constants.FIRST_YEAR) if start_year is None else start_year
    if not constants.FIRST_YEAR <= first <= last <= this_year():
        raise InvalidInput(
            f"Years go from {constants.FIRST_YEAR} to {this_year()}, the first one "
            "before the last."
        )
    code = check_state(state)
    filters = both(
        between("FAILYR", str(first), str(last)),
        f"PSTALP:{code}" if code else None,
        None if include_assistance else "RESTYPE:FAILURE",
    )
    return Request(constants.FAILURES, filters), first, last


def _loss(row: Row) -> float | None:
    """The estimated loss, or None for a 0 that stands for a figure still to come."""
    loss = number(row, "COST")
    to_come = constants.LOSS_TO_COME in (text(row, "COMMENTS") or "")
    return None if loss == 0 and to_come else loss


def _failure(row: Row) -> Failure:
    day = iso_date(text(row, "FAILDATE"))
    if day is None:
        raise UpstreamError(f"FDIC sent no date for the failure of {row['NAME']}.")
    how = text(row, "RESTYPE1")
    return Failure(
        name=row["NAME"],
        cert=whole(row, "CERT") or None,
        city=text(row, "CITY"),
        state=text(row, "PSTALP"),
        date=day,
        kind=str(row["RESTYPE"]).lower(),
        resolution=constants.RESOLUTIONS.get(how, how) if how else None,
        acquirer=text(row, "BIDNAME"),
        assets=number(row, "QBFASSET"),
        deposits=number(row, "QBFDEP"),
        estimated_loss=_loss(row),
        loss_as_of=text(row, "COSTMOSTRECENTASOF"),
    )


def _total(values: list[float | None]) -> float | None:
    """The sum, or None if a value is missing: without it the sum would be too low."""
    known = [v for v in values if v is not None]
    return sum(known) if len(known) == len(values) else None


def _failure_year(year: int, banks: list[Failure]) -> FailureYear:
    losses = _total([b.estimated_loss for b in banks])
    return FailureYear(
        year=year,
        count=len(banks),
        assets=_total([b.assets for b in banks]),
        deposits=_total([b.deposits for b in banks]),
        estimated_loss=losses if year >= constants.FIRST_LOSS_YEAR else None,
    )


async def get_failures(
    start_year: int | None,
    end_year: int | None,
    state: str | None,
    include_assistance: bool,
    limit: int,
) -> FailuresResult:
    if not 0 <= limit <= MAX_LISTED:
        raise InvalidInput(f"limit goes from 0 to {MAX_LISTED}.")
    request, first, last = resolve_failures(
        start_year, end_year, state, include_assistance
    )
    reply = await fetch(request)
    # Two banks of the same name have failed on the same day.
    banks = sorted(map(_failure, reply.rows), key=lambda b: (b.name, b.cert or 0))
    banks.sort(key=lambda b: b.date, reverse=True)
    by_year: dict[int, list[Failure]] = {y: [] for y in range(last, first - 1, -1)}
    for bank in banks:
        by_year[int(bank.date[:4])].append(bank)

    warnings = list(FAILURES_WARNINGS)
    if any(b.kind == "assistance" for b in banks):
        warnings.append(
            "Includes banks that got assistance and stayed open. They are not failures."
        )
    if len(banks) > limit:
        warnings.append(f"`banks` lists {limit} of {len(banks)}. Raise limit for more.")
    return FailuresResult(
        total=len(banks),
        years=[_failure_year(year, found) for year, found in by_year.items()],
        banks=banks[:limit],
        units=constants.THOUSANDS,
        citation=cite(constants.FAILURES, f"failures of {first} to {last}", reply),
        warnings=warnings,
        provenance=reply.provenance,
    )


def newest_deposits_year(today: date) -> int:
    """FDIC counts deposits each June 30 and publishes them in September."""
    return today.year if today.month >= 10 else today.year - 1


def resolve_deposits(state: str, year: int | None) -> tuple[Request, str, int]:
    """The request, the state's code and the year."""
    code = check_state(state)
    if code is None:
        raise InvalidInput("Give a state.")
    today = datetime.now(UTC).date()
    year = newest_deposits_year(today) if year is None else year
    if not constants.FIRST_DEPOSITS_YEAR <= year <= today.year:
        raise InvalidInput(
            f"Years go from {constants.FIRST_DEPOSITS_YEAR} to {today.year}."
        )
    return Request(constants.DEPOSITS, f"YEAR:{year} AND STALPBR:{code}"), code, year


def county_key(name: str) -> str:
    """'Fairfax City' and 'Fairfax (City)' are one; 'Fairfax' is the county."""
    words = name.casefold().replace("(", " ").replace(")", " ").split()
    if len(words) > 1 and words[-1] in ("county", "parish"):
        words.pop()
    return " ".join(words)


def connecticut_warnings(code: str, county: str | None, year: int) -> list[str]:
    """Refuse a county that Connecticut no longer has, and say that its areas changed."""
    if code != "CT":
        return []
    first = constants.CONNECTICUT_REGIONS_YEAR
    if (
        county is not None
        and year >= first
        and county_key(county) in constants.CONNECTICUT_COUNTIES
    ):
        raise NotFound(
            f"FDIC gives Connecticut by planning region since {first}, not by county. "
            "Leave out `county` for the state, or name a region such as Capitol or "
            f"Western Connecticut. {county} is available until {first - 1}."
        )
    return [
        (
            f"For Connecticut, FDIC has eight counties until {first - 1} and nine "
            f"planning regions since {first}, with other borders. Do not compare one "
            "with the other."
        )
    ]


async def get_local_deposits(
    state: str, county: str | None, year: int | None, limit: int
) -> LocalDepositsResult:
    if not 1 <= limit <= MAX_LISTED:
        raise InvalidInput(f"limit goes from 1 to {MAX_LISTED}.")
    request, code, year = resolve_deposits(state, year)
    areas = connecticut_warnings(code, county, year)
    reply = await fetch(request)
    if not reply.rows:
        raise NotFound(
            f"FDIC has no deposits for {constants.STATES[code]} in {year}. It "
            "publishes each year in September."
        )
    rows, area = reply.rows, constants.STATES[code]
    if county is not None:
        names = {county_key(n): n for r in rows if (n := text(r, "CNTYNAMB"))}
        key = county_key(county)
        if key not in names:
            close = get_close_matches(key, names, n=5, cutoff=0.5)
            raise NotFound(
                f"No branches in {county!r}, {area}, in {year}. "
                + (
                    f"Closest names: {', '.join(names[c] for c in close)}."
                    if close
                    else f"Some that have them: {', '.join(sorted(names.values())[:10])}."
                )
            )
        rows = [r for r in rows if county_key(text(r, "CNTYNAMB") or "") == key]
        area = f"{names[key]}, {area}"

    by_bank: dict[int, list[Row]] = {}
    for row in rows:
        by_bank.setdefault(int(row["CERT"]), []).append(row)
    held = {
        cert: sum(number(r, "DEPSUMBR") or 0 for r in found)
        for cert, found in by_bank.items()
    }
    total = sum(held.values())
    order = sorted(held, key=lambda cert: (-held[cert], cert))
    warnings = [*DEPOSITS_WARNINGS, *areas]
    if len(order) > limit:
        warnings.append(f"`banks` lists {limit} of {len(order)}. Raise limit for more.")
    return LocalDepositsResult(
        area=area,
        date=f"{year}-06-30",
        institutions=len(order),
        branches=len(rows),
        deposits=total,
        banks=[
            LocalBank(
                cert=cert,
                name=by_bank[cert][0]["NAMEFULL"],
                branches=len(by_bank[cert]),
                deposits=held[cert],
                share=100 * held[cert] / total if total else None,
            )
            for cert in order[:limit]
        ],
        units=DEPOSITS_UNITS,
        citation=cite(constants.DEPOSITS, f"deposits on June 30, {year}", reply),
        warnings=warnings,
        provenance=reply.provenance,
    )
