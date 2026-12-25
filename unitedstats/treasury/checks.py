"""Reads Treasury figures again for check_answer."""

from collections.abc import Awaitable, Callable

from unitedstats.answer_check.periods import day_windows, parts
from unitedstats.answer_check.reading import read_each, split_id
from unitedstats.answer_check.schemas import (
    Reading,
    ReadObservation,
    ReadSeries,
    Wanted,
)
from unitedstats.core.errors import InvalidInput, NotFound
from unitedstats.core.models import Provenance
from unitedstats.treasury import budget, constants, debt, interest
from unitedstats.treasury.schemas import BreakdownResult, DebtResult

Read = tuple[dict[str, ReadObservation], list[Provenance]]
DOLLARS = "U.S. dollars"


def _of_kind(wanted: Wanted, kind: str) -> list[str]:
    return sorted(p for p in wanted.periods if parts(p).kind == kind)


def _covers(months: int) -> str | None:
    return None if months == 12 else f"{months} of its 12 months"


def _field(name: str, allowed: tuple[str, ...]) -> str:
    if name.lower() not in allowed:
        raise InvalidInput(f"Treasury has no {name!r} here. Use {', '.join(allowed)}.")
    return name.lower()


async def _debt(name: str, wanted: Wanted) -> Read:
    field = _field(name, ("total", "held_by_public", "intragovernmental"))
    results: list[DebtResult] = []

    async def read(
        frequency: debt.Frequency, start: str | None, end: str | None
    ) -> None:
        try:
            results.append(await debt.get_debt(frequency, start, end))
        except NotFound:
            pass

    days = day_windows(wanted.periods, wanted.changes)
    years = _of_kind(wanted, "F")
    if days:
        await read("day", None, None)
    for start, end in days:
        await read("day", start.isoformat(), end.isoformat())
    if years:
        await read("fiscal_year", "1789", None)
    if _of_kind(wanted, "M") or not results:
        await read("month_end", None, None)
    for month in _of_kind(wanted, "M"):
        year, _, number = parts(month)
        await read("month_end", f"{year - 1}-{number:02d}", month)
    only_total = "Treasury gives only the total for a fiscal year; use its September"
    observations = {
        row.period: ReadObservation(
            value := getattr(row, field),
            footnotes=(only_total,)
            if value is None and row.period.startswith("FY")
            else (),
        )
        for result in results
        for row in result.rows
    }
    return observations, [result.provenance for result in results]


async def _budget(name: str, wanted: Wanted) -> Read:
    field = _field(name, ("receipts", "outlays", "deficit"))
    first = constants.BUDGET.since
    months = await budget.get_budget("month", first, None, None)
    years = await budget.get_budget("fiscal_year", first[:4], None, None)
    observations = {
        row.period: ReadObservation(
            getattr(row, field),
            partial=_covers(row.months) if row.period.startswith("FY") else None,
        )
        for row in months.rows + years.rows
    }
    return observations, [months.provenance]


async def _breakdown(name: str, wanted: Wanted) -> Read:
    side, category = split_id(name, 2, "'breakdown/outlays/Net Interest'")
    side = _field(side, ("receipts", "outlays"))
    newest = await budget.get_breakdown(None, None)
    lines = {r.category.lower(): r.category for r in newest.rows if r.side == side}
    if category.lower() not in lines:
        raise InvalidInput(
            f"Treasury has no {side} line {category!r}. Use: {'; '.join(lines.values())}."
        )
    asked = set()
    for period in wanted.periods:
        year, kind, number = parts(period)
        if kind == "F":
            asked |= {f"{year}-09", f"{year - 1}-09"}
        elif kind == "M":
            before = f"{year - 1}-12" if number == 1 else f"{year}-{number - 1:02d}"
            asked |= {period, before, f"{year - 1}-{number:02d}"}
    results: list[BreakdownResult] = [newest]
    months = sorted(asked)
    for start in range(0, len(months), budget.MAX_MONTHS):
        try:
            chunk = months[start : start + budget.MAX_MONTHS]
            results.append(await budget.get_breakdown(chunk, None))
        except NotFound:
            continue
    observations: dict[str, ReadObservation] = {}
    for result in results:
        for row in result.rows:
            if row.side != side or row.category.lower() != category.lower():
                continue
            observations[row.month] = ReadObservation(row.month_amount)
            year, _, number = parts(row.month)
            covered = (number - 10) % 12 + 1
            key = f"FY{year + (number >= 10)}"
            # Of a year that is not over, only the newest month counts.
            if covered == 12 or result is newest:
                observations[key] = ReadObservation(
                    row.fiscal_year_to_date, partial=_covers(covered)
                )
    return observations, [result.provenance for result in results]


async def _interest(name: str, wanted: Wanted) -> Read:
    field = _field(name, ("total", "public_issues", "government_accounts"))
    first = constants.INTEREST.since
    months = await interest.get_interest("month", first, None)
    years = await interest.get_interest("fiscal_year", str(int(first[:4]) + 1), None)
    observations = {
        row.period: ReadObservation(
            getattr(row, field),
            partial=_covers(row.months) if row.period.startswith("FY") else None,
        )
        for row in months.rows + years.rows
    }
    return observations, [months.provenance]


async def _rates(name: str, wanted: Wanted) -> Read:
    result = await interest.get_rates(constants.RATES.since, None, name)
    observations = {
        row.month: ReadObservation(row.rate)
        for row in result.rows
        if row.security.lower() == name.lower()
    }
    if not observations:
        near = "; ".join(sorted({row.security for row in result.rows}))
        raise InvalidInput(f"Treasury has no security {name!r}. Close names: {near}.")
    return observations, [result.provenance]


KINDS: dict[str, tuple[Callable[[str, Wanted], Awaitable[Read]], str]] = {
    "debt": (_debt, DOLLARS),
    "budget": (_budget, DOLLARS),
    "breakdown": (_breakdown, DOLLARS),
    "interest": (_interest, DOLLARS),
    "rates": (_rates, "Percent per year"),
}


async def _read(series_id: str, wanted: Wanted) -> tuple[ReadSeries, list[Provenance]]:
    form = "one of these, a slash and a name: " + ", ".join(KINDS)
    kind, name = split_id(series_id, 2, form)
    if kind.lower() not in KINDS:
        raise InvalidInput(f"{series_id!r} is not a series_id. Write it as {form}.")
    read, units = KINDS[kind.lower()]
    observations, provenance = await read(name, wanted)
    series = ReadSeries(observations, units=units, place="United States")
    return series, provenance


async def read_series(wanted: dict[str, Wanted]) -> Reading:
    return await read_each(wanted, _read)
