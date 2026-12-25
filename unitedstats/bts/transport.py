"""National transport figures by month, quarter or year."""

import re
from collections.abc import Sequence
from datetime import UTC, date, datetime
from typing import NamedTuple

from unitedstats.bts import constants
from unitedstats.bts.client import Table, fetch
from unitedstats.bts.constants import MISPLACED, SERIES, Dataset, Name, Series
from unitedstats.bts.schemas import Observation, TransportResult, TransportSeries
from unitedstats.core.errors import InvalidInput, NotFound
from unitedstats.core.shared import together

PERIOD = re.compile(r"(\d{4})(?:-(0[1-9]|1[0-2])|-Q([1-4]))?", re.ASCII)
NOT_ADJUSTED = "not seasonally adjusted"


class Request(NamedTuple):
    names: list[Name]
    # The first and last month, as '2025-01'.
    start: str | None
    end: str | None
    adjusted: bool
    yearly: bool

    @property
    def datasets(self) -> list[Dataset]:
        return list(dict.fromkeys(SERIES[name].dataset for name in self.names))

    def fields(self, series: Series) -> tuple[str, ...]:
        return (series.adjusted,) if self.adjusted else series.fields

    def newest(self, series: Series) -> int | None:
        """How many periods to give, or None if the caller chose the dates."""
        if self.start or self.end:
            return None
        if self.yearly:
            return constants.DEFAULT_YEARS
        quarterly = series.quarterly
        return constants.DEFAULT_QUARTERS if quarterly else constants.DEFAULT_MONTHS


def _month(value: str | None, last: bool) -> str | None:
    """The first or last month of '2025', '2025-Q3' or '2025-08'."""
    if value is None:
        return None
    match = PERIOD.fullmatch(value.strip().upper())
    if not match:
        raise InvalidInput(
            f"{value!r} is not a period. Write it like '2025-08', '2025-Q3' or '2025'."
        )
    year, month, quarter = match.groups()
    if quarter:
        month = f"{int(quarter) * 3 - (0 if last else 2):02}"
    return f"{year}-{month or ('12' if last else '01')}"


def resolve(
    series: Sequence[Name],
    start: str | None,
    end: str | None,
    seasonally_adjusted: bool,
    yearly: bool,
) -> Request:
    names = list(dict.fromkeys(series))
    if not names:
        raise InvalidInput(f"Name at least one series: {', '.join(SERIES)}.")
    first, last = _month(start, False), _month(end, True)
    if first and last and first > last:
        raise InvalidInput(f"The start, {start}, is after the end, {end}.")
    if yearly:
        if other := [n for n in names if not SERIES[n].adds_up]:
            raise InvalidInput(
                f"The periods of {', '.join(other)} cannot be added into a year. Ask "
                "for them without `yearly`."
            )
        if seasonally_adjusted:
            raise InvalidInput(
                "A year is added from the unadjusted months. Leave out one of "
                "`yearly` and `seasonally_adjusted`."
            )
        if any(p and not re.fullmatch(r"\d{4}", p.strip()) for p in (start, end)):
            raise InvalidInput("With `yearly`, write start and end like '2025'.")
    if seasonally_adjusted and (
        other := [n for n in names if not (SERIES[n].adjusted or _always(n))]
    ):
        raise InvalidInput(
            f"BTS has no seasonally adjusted version of {', '.join(other)}. Ask for "
            "them in another call, without `seasonally_adjusted`."
        )
    return Request(names, first, last, seasonally_adjusted, yearly)


def _always(name: Name) -> bool:
    return SERIES[name].always_adjusted


def period_of(month: str, series: Series) -> str:
    if not series.quarterly:
        return month
    return f"{month[:4]}-Q{(int(month[5:]) + 2) // 3}"


def read(
    table: Table, series: Series, fields: tuple[str, ...]
) -> dict[str, float | None]:
    """Month -> value, from the first figure to the newest. Null for a gap between."""
    found: dict[str, float | None] = {}
    for month, values in sorted(table.months.items()):
        # BTS writes a quarter's figure in the row of its first month.
        if series.quarterly and int(month[5:]) % 3 != 1:
            continue
        parts = [values.get(field) for field in fields]
        known = [part for part in parts if part is not None]
        whole = len(known) == len(parts)
        found[month] = (
            round(sum(known) * series.scale, series.decimals) if whole else None
        )
    given = [month for month, value in found.items() if value is not None]
    return {m: v for m, v in found.items() if given[0] <= m <= given[-1]}


def by_year(months: dict[str, float | None], series: Series) -> dict[str, float | None]:
    """Each year's sum, or null for one with a missing part. A year not over is left out."""
    parts = 4 if series.quarterly else 12
    years: dict[str, list[float | None]] = {}
    for month, value in months.items():
        years.setdefault(month[:4], []).append(value)
    return {
        year: None if None in values else sum(v for v in values if v is not None)
        for year, values in years.items()
        if len(values) == parts
    }


def _age(month: str, today: date) -> int:
    return (today.year - int(month[:4])) * 12 + today.month - int(month[5:])


def _stale(name: Name, newest: str) -> list[str]:
    series = SERIES[name]
    if _age(newest, datetime.now(UTC).date()) <= series.stale_after:
        return []
    return [
        (
            f"BTS seems to have stopped updating {name}: its newest figure is for "
            f"{period_of(newest, series)}. Do not give it as the current one. Look at "
            f"{series.agency}."
        )
    ]


def _conflicts(table: Table, name: Name, fields: tuple[str, ...]) -> list[str]:
    return [
        f"BTS lists {month} twice for {name}, with different values "
        f"({' and '.join(f'{v:,}' for v in values)}), so it is null here."
        for (field, month), values in table.conflicts.items()
        if field in fields
    ]


async def get_transport(
    series: Sequence[Name],
    start: str | None = None,
    end: str | None = None,
    seasonally_adjusted: bool = False,
    yearly: bool = False,
) -> TransportResult:
    request = resolve(series, start, end, seasonally_adjusted, yearly)
    tables = dict(
        zip(
            request.datasets,
            await together([lambda d=d: fetch(d) for d in request.datasets]),
            strict=True,
        )
    )
    results, urgent, notes = [], [], []
    for name in request.names:
        chosen = SERIES[name]
        always = chosen.always_adjusted
        fields = chosen.fields if always else request.fields(chosen)
        table = tables[chosen.dataset]
        months = read(table, chosen, fields)
        newest = max(months)
        urgent += _stale(name, newest) + _conflicts(table, name, fields)
        values = by_year(months, chosen) if yearly else months
        first, last = request.start or "", request.end or "9999-12"
        if yearly:
            first, last = first[:4], last[:4]
        kept = [(p, v) for p, v in values.items() if first <= p <= last]
        if count := request.newest(chosen):
            kept = kept[-count:]
        if not kept:
            urgent.append(
                f"BTS has nothing for {name} in the period asked for. It has "
                f"{period_of(min(months), chosen)} to {period_of(newest, chosen)}"
                + (", and gives a year only when it is complete." if yearly else ".")
            )
        elif request.end and not yearly and newest < request.end:
            notes.append(
                f"The newest figure of {name} is for {period_of(newest, chosen)}."
            )
        periods = [p if yearly else period_of(p, chosen) for p, _ in kept]
        missing = {
            p for p, (_, value) in zip(periods, kept, strict=True) if value is None
        }
        if name == "traffic_deaths" and missing & {"2025", "2025-Q2"}:
            urgent.append(MISPLACED)
        notes += chosen.notes
        results.append(
            TransportSeries(
                series=name,
                title=chosen.title,
                units=chosen.units,
                seasonally_adjusted=always or request.adjusted,
                agency=chosen.agency,
                newest_period=period_of(newest, chosen),
                observations=[
                    Observation(period=p, value=v)
                    for p, (_, v) in zip(periods, kept, strict=True)
                ],
            )
        )
    size = sum(len(r.observations) for r in results)
    if not size:
        raise NotFound(" ".join(urgent))
    if size > constants.MAX_ROWS:
        raise InvalidInput(
            f"That is {size:,} figures, and one call gives up to {constants.MAX_ROWS:,}. "
            "Ask for fewer series or a shorter period."
        )
    if yearly:
        notes.append("Years are sums of BTS's months or quarters, made by this server.")
    return TransportResult(
        series=results,
        citations=[
            cite(d, [n for n in request.names if SERIES[n].dataset == d], tables[d])
            for d in request.datasets
        ],
        warnings=list(dict.fromkeys(urgent + notes)),
        provenance=[tables[d].provenance for d in request.datasets],
    )


def cite(dataset: Dataset, names: list[Name], table: Table) -> str:
    makers = dict.fromkeys(SERIES[name].agency for name in names)
    others = "; ".join(maker for maker in makers if maker != constants.BTS)
    updated = f"updated {table.updated}, " if table.updated else ""
    return (
        f"{constants.BTS}, {dataset.title} ({', '.join(names)}), {dataset.page}, "
        + (f"with data from {others}, " if others else "")
        + f"{updated}retrieved {table.provenance.queried_at:%Y-%m-%d}."
    )
