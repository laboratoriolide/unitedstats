"""Reads FDIC figures again for check_answer."""

from collections.abc import Awaitable, Callable, Sequence
from datetime import UTC, datetime

from unitedstats.answer_check.periods import parts
from unitedstats.answer_check.reading import pick, read_each, split_id
from unitedstats.answer_check.schemas import (
    Reading,
    ReadObservation,
    ReadSeries,
    Wanted,
)
from unitedstats.core.errors import InvalidInput, NotFound
from unitedstats.core.models import Provenance
from unitedstats.fdic import banks, constants, industry
from unitedstats.fdic.client import check_state
from unitedstats.fdic.schemas import FinancialsRow, IndustryRow

Read = tuple[ReadSeries, list[Provenance]]
NATION = "United States"
DOLLARS = (
    "assets",
    "deposits",
    "domestic_deposits",
    "net_loans",
    "equity",
    "net_income",
    "net_income_year_to_date",
)
PERCENTS = (
    "return_on_assets",
    "return_on_equity",
    "net_interest_margin",
    "noncurrent_loan_rate",
    "net_charge_off_rate",
    "cet1_ratio",
)


def _units(field: str) -> str:
    if field in PERCENTS:
        return "Percent"
    if field in (*DOLLARS, "uninsured_deposits", "estimated_loss"):
        return "Thousands of U.S. dollars"
    return {"count": "Bank failures"}.get(field, field.capitalize())


def _place(name: str) -> tuple[str | None, str]:
    """The state's code, or None for the nation, and the name of the place."""
    if name.lower() == NATION.lower():
        return None, NATION
    code = check_state(name)
    return code, constants.STATES[code or ""]


def _quarters(
    rows: Sequence[tuple[str, FinancialsRow | IndustryRow]], field: str
) -> dict[str, ReadObservation]:
    found = {period: ReadObservation(getattr(row, field)) for period, row in rows}
    if field == "net_income":
        # A fourth quarter's total since January is the income of the year.
        found |= {
            period[:4]: ReadObservation(row.net_income_year_to_date)
            for period, row in rows
            if period.endswith("Q4")
        }
    return found


async def _bank(rest: str, wanted: Wanted) -> Read:
    cert, name = split_id(rest, 2, "'bank/628/assets'")
    if not cert.isdigit():
        raise InvalidInput(
            f"{cert!r} is not a certificate number. fdic_search_banks gives them."
        )
    allowed = (*DOLLARS, "uninsured_deposits", *PERCENTS, "offices", "employees")
    field = pick(name, allowed, "figure of a bank")
    result = await banks.get_financials([int(cert)], constants.FIRST_QUARTER, None)
    rows = [(row.quarter, row) for row in result.rows]
    return ReadSeries(_quarters(rows, field), units=_units(field)), [result.provenance]


async def _industry(rest: str, wanted: Wanted) -> Read:
    name, place = split_id(rest, 2, "'industry/net_income/United States'")
    field = pick(name, ("institutions", *DOLLARS), "industry figure")
    state, place = _place(place)
    result = await industry.get_industry(
        "quarter", state, constants.FIRST_QUARTER, None
    )
    rows = [(row.period, row) for row in result.rows]
    series = ReadSeries(_quarters(rows, field), units=_units(field), place=place)
    return series, [result.provenance]


async def _commercial(rest: str, wanted: Wanted) -> Read:
    name, place = split_id(rest, 2, "'commercial/institutions/United States'")
    allowed = ("institutions", "branches", "assets", "deposits")
    field = pick(name, (*allowed, "net_loans", "equity", "net_income"), "figure")
    state, place = _place(place)
    result = await industry.get_industry("year", state, str(constants.FIRST_YEAR), None)
    series = ReadSeries(
        {row.period: ReadObservation(getattr(row, field)) for row in result.rows},
        units=_units(field),
        place=place,
    )
    return series, [result.provenance]


async def _failures(rest: str, wanted: Wanted) -> Read:
    name, place = split_id(rest, 2, "'failures/count/United States'")
    field = pick(name, ("count", "assets", "deposits", "estimated_loss"), "figure")
    state, place = _place(place)
    result = await industry.get_failures(constants.FIRST_YEAR, None, state, False, 0)
    this_year = industry.this_year()
    series = ReadSeries(
        {
            str(row.year): ReadObservation(
                getattr(row, field),
                partial="the failures FDIC has listed so far"
                if row.year == this_year
                else None,
            )
            for row in result.years
        },
        units=_units(field),
        place=place,
    )
    return series, [result.provenance]


async def _deposits(rest: str, wanted: Wanted) -> Read:
    """Deposits each June 30, under the year. The place is 'Texas' or 'Dallas, Texas'."""
    county, _, state = rest.rpartition(",")
    _, place = _place(state.strip())
    where = (place, county.strip() or None)
    results = [await industry.get_local_deposits(*where, None, 1)]
    newest = int(results[0].date[:4])
    years = {parts(p).year for p in wanted.periods}
    if wanted.changes:
        years |= {year - 1 for year in years}
    for year in sorted(years):
        if constants.FIRST_DEPOSITS_YEAR <= year <= datetime.now(UTC).year and (
            year != newest
        ):
            try:
                results.append(await industry.get_local_deposits(*where, year, 1))
            except NotFound:
                continue
    series = ReadSeries(
        {r.date[:4]: ReadObservation(r.deposits) for r in results},
        units=_units("deposits"),
        place=place,
    )
    return series, [r.provenance for r in results]


KINDS: dict[str, Callable[[str, Wanted], Awaitable[Read]]] = {
    "bank": _bank,
    "industry": _industry,
    "commercial": _commercial,
    "failures": _failures,
    "deposits": _deposits,
}


async def _read(series_id: str, wanted: Wanted) -> Read:
    form = "one of these, a slash and the rest: " + ", ".join(KINDS)
    kind, rest = split_id(series_id, 2, form)
    return await KINDS[pick(kind, KINDS, "kind of FDIC series")](rest, wanted)


async def read_series(wanted: dict[str, Wanted]) -> Reading:
    return await read_each(wanted, _read)
