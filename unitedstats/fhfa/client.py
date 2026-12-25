"""Reads the FHFA House Price Index master file. It needs no key."""

import asyncio
import csv
import io
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal, NamedTuple

from unitedstats.core import cache
from unitedstats.core.errors import InvalidInput, NotFound, UpstreamError
from unitedstats.core.http import get_file
from unitedstats.core.models import Provenance
from unitedstats.fhfa import constants
from unitedstats.fhfa.constants import (
    INDEXES,
    LEVELS,
    STEPS_PER_YEAR,
    Frequency,
    IndexName,
    Level,
)
from unitedstats.fhfa.schemas import (
    Coverage,
    Place,
    PlacePrices,
    PlacesResult,
    PricePoint,
    PricesResult,
    RankedPlace,
    RankingResult,
)

RankBy = Literal["quarter", "year", "five_years"]
PERIOD = re.compile(r"(?P<year>\d{4})(-(0[1-9]|1[0-2])|-Q[1-4])?")
COMPUTED = (
    "FHFA publishes the index level; UnitedStats computes the percent changes with "
    "FHFA's formula, from levels rounded to two decimals, so one can differ by 0.01 "
    "from FHFA's own. Prices are nominal, not adjusted for inflation. FHFA revises "
    "past values at every release."
)


class Values(NamedTuple):
    unadjusted: float | None
    adjusted: float | None
    standard_error: float | None
    # FHFA's warning about this one period.
    note: str | None


@dataclass
class Series:
    place_id: str
    name: str
    level: str
    values: dict[str, Values] = field(default_factory=dict)

    def index(self, adjusted: bool) -> dict[str, float]:
        """Period -> level, without the periods FHFA leaves blank."""
        pairs = (
            (p, v.adjusted if adjusted else v.unadjusted)
            for p, v in sorted(self.values.items())
        )
        return {period: value for period, value in pairs if value is not None}


# (index, frequency) -> place_id -> series
Master = dict[tuple[str, str], dict[str, Series]]


def _number(text: str) -> float | None:
    text = text.strip("() ")
    return None if text in ("", "-", ".") else float(text)


def parse(content: bytes) -> Master:
    """The main indexes. Leaves out the distress-free and non-metropolitan ones."""
    master: Master = {}
    try:
        for row in csv.DictReader(io.StringIO(content.decode("utf-8-sig"))):
            if row["hpi_type"] != "traditional" and row["level"] != "Puerto Rico":
                continue
            monthly = row["frequency"] == "monthly"
            number = int(row["period"])
            period = f"{row['yr']}-{number:02}" if monthly else f"{row['yr']}-Q{number}"
            places = master.setdefault((row["hpi_flavor"], row["frequency"]), {})
            series = places.setdefault(
                row["place_id"],
                Series(
                    row["place_id"],
                    row["place_name"],
                    row["level"],
                ),
            )
            if period in series.values:
                raise UpstreamError(
                    f"The FHFA file has {period} twice for {row['place_name']}."
                )
            series.values[period] = Values(
                _number(row["index_nsa"]),
                _number(row["index_sa"]),
                _number(row["rstderr"]),
                row["note"].strip("* \t").removeprefix("Note: ") or None,
            )
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        if isinstance(exc, UpstreamError):
            raise
        raise UpstreamError("The FHFA file has an unexpected layout.") from exc
    if not master:
        raise UpstreamError("The FHFA file has an unexpected layout.")
    return master


async def _load() -> tuple[Master, datetime, bool]:
    async def read() -> tuple[Master, datetime]:
        download = await get_file(constants.FILE)
        # The file is large; keep the server free while it is read.
        master = await asyncio.to_thread(parse, download.content)
        return master, download.retrieved_at

    (master, when), cached = await cache.load(
        constants.FILE, read, cache.until_release(constants.RELEASE_TIME)
    )
    return master, when, cached


def shift(period: str, steps: int) -> str:
    """The period `steps` months or quarters earlier."""
    year, _, part = period.partition("-")
    quarterly = part.startswith("Q")
    size = 4 if quarterly else 12
    total = int(year) * size + int(part.lstrip("Q")) - 1 - steps
    number = total % size + 1
    return f"{total // size}-" + (f"Q{number}" if quarterly else f"{number:02}")


def change(values: dict[str, float], period: str, steps: int) -> float | None:
    now, before = values.get(period), values.get(shift(period, steps))
    return None if now is None or not before else round((now / before - 1) * 100, 2)


def check_period(period: str | None, frequency: Frequency) -> str | None:
    """'2026-q3' -> '2026-Q3'. A year alone stands for all of it."""
    if period is None:
        return None
    period = period.strip().upper()
    quarterly = "Q" in period
    if not PERIOD.fullmatch(period) or (
        len(period) > 4 and quarterly != (frequency == "quarterly")
    ):
        example = "2026-Q3" if frequency == "quarterly" else "2026-09"
        raise InvalidInput(
            f"{period!r} is not a {frequency} period. Write {example} or 2026."
        )
    return period


def check_range(
    start: str | None, end: str | None, frequency: Frequency
) -> tuple[str | None, str | None]:
    start, end = check_period(start, frequency), check_period(end, frequency)
    if start and end and not in_range(start, None, end):
        raise InvalidInput("start is after end.")
    return start, end


def in_range(period: str, start: str | None, end: str | None) -> bool:
    # Periods of one frequency sort as text, and '2026' comes before '2026-01'.
    return (not start or period >= start) and (not end or period[: len(end)] <= end)


def uses_adjusted(index: IndexName, seasonally_adjusted: bool) -> bool:
    return seasonally_adjusted and INDEXES[index].adjusted


def _places(
    master: Master, index: IndexName, frequency: Frequency
) -> dict[str, Series]:
    try:
        return master[index, frequency]
    except KeyError:
        raise UpstreamError(
            f"The FHFA file has no {frequency} {index} index."
        ) from None


def _coverage(master: Master, place_id: str) -> list[Coverage]:
    found = []
    for name in INDEXES:
        for frequency in STEPS_PER_YEAR:
            series = master.get((name, frequency), {}).get(place_id)
            periods = list(series.index(False)) if series else []
            if periods:
                found.append(
                    Coverage(
                        index=name,
                        frequency=frequency,
                        first_period=periods[0],
                        last_period=periods[-1],
                    )
                )
    return found


def _all_places(master: Master) -> dict[str, Series]:
    return {i: s for places in master.values() for i, s in places.items()}


def _matches(places: Iterable[Series], query: str) -> list[Series]:
    words = set(re.findall(r"\w+", query.casefold()))
    found = [
        s
        for s in places
        if words
        and (
            query.strip().casefold() == s.place_id.casefold()
            or all(w in s.name.casefold() for w in words)
        )
    ]
    # States and divisions before metros, then by name.
    return sorted(found, key=lambda s: (s.level == LEVELS["metro"], s.name))


def _find(master: Master, places: dict[str, Series], wanted: str, label: str) -> Series:
    key = wanted.strip().casefold()
    for series in places.values():
        if key in (series.place_id.casefold(), series.name.casefold()):
            return series
    everywhere = _all_places(master)
    known = next(
        (
            s
            for s in everywhere.values()
            if key in (s.place_id.casefold(), s.name.casefold())
        ),
        None,
    )
    if known:
        options = ", ".join(
            f"{c.index} {c.frequency}" for c in _coverage(master, known.place_id)
        )
        raise NotFound(f"No {label} index for {known.name}. It has: {options}.")
    # "Denver" is the metro whose name starts with it, if only one does.
    metros = [
        s
        for s in places.values()
        if s.name.casefold().startswith(tuple(key + end for end in "-, "))
    ]
    if key and len(metros) == 1:
        return metros[0]
    close = [f"{s.place_id} ({s.name})" for s in _matches(places.values(), wanted)[:8]]
    raise NotFound(
        f"FHFA has no place {wanted!r}. "
        + (f"Did you mean {', '.join(close)}?" if close else "Try fhfa_search_places.")
    )


def _base(index: IndexName, frequency: Frequency, level: str) -> str:
    if index == "all-transactions":
        return "1995-Q1" if level == LEVELS["metro"] else "1980-Q1"
    return "1991-01" if frequency == "monthly" else "1991-Q1"


def _units(values: dict[str, float], base: str) -> str:
    # A few series start later or keep another base. Only state one the data shows.
    return f"Index, {base}=100" if values.get(base) == 100 else "Index"


def _citation(index: IndexName, detail: str, adjusted: bool, when: datetime) -> str:
    adjustment = "seasonally adjusted" if adjusted else "not seasonally adjusted"
    return (
        f"Source: FHFA HPI®, {index} index, {detail}, {adjustment}. Federal Housing "
        f"Finance Agency, {constants.PAGE}, retrieved {when:%Y-%m-%d}."
    )


def _provenance(when: datetime, cached: bool, limits: str) -> Provenance:
    return Provenance(
        source="fhfa-hpi-master-file",
        url=constants.FILE,
        queried_at=when,
        cached=cached,
        limits=limits,
        licence=constants.LICENCE,
        notice=constants.NOTICE,
    )


async def search_places(query: str) -> PlacesResult:
    master, when, cached = await _load()
    found = _matches(_all_places(master).values(), query)
    return PlacesResult(
        matches=[
            Place(
                place_id=s.place_id,
                name=s.name,
                level=s.level,
                available=_coverage(master, s.place_id),
            )
            for s in found[: constants.MAX_MATCHES]
        ],
        total_matches=len(found),
        provenance=_provenance(
            when, cached, f"At most {constants.MAX_MATCHES} matches."
        ),
    )


def resolve_places(places: list[str]) -> list[str]:
    names = list(dict.fromkeys(p.strip() for p in places if p.strip()))
    if not 1 <= len(names) <= constants.MAX_PLACES:
        raise InvalidInput(f"Give 1 to {constants.MAX_PLACES} places.")
    return names


async def get_prices(
    places: list[str],
    index: IndexName,
    frequency: Frequency,
    seasonally_adjusted: bool,
    start: str | None,
    end: str | None,
) -> PricesResult:
    names = resolve_places(places)
    start, end = check_range(start, end, frequency)
    if frequency == "monthly" and index != "purchase-only":
        raise InvalidInput("Only the purchase-only index is monthly.")
    adjusted = uses_adjusted(index, seasonally_adjusted)
    per_year = STEPS_PER_YEAR[frequency]
    master, when, cached = await _load()
    available = _places(master, index, frequency)
    label = f"{frequency} {index}"

    chosen = {
        s.place_id: s for s in (_find(master, available, n, label) for n in names)
    }
    results, warnings, total = [], [], 0
    for series in chosen.values():
        values = series.index(adjusted)
        periods = [p for p in values if in_range(p, start, end)]
        if not start and not end:
            periods = periods[-per_year - 1 :]
        if not periods:
            span = f" It runs from {min(values)} to {max(values)}." if values else ""
            warnings.append(f"No {label} index for {series.name} then.{span}")
            continue
        total += len(periods)
        results.append(
            PlacePrices(
                place_id=series.place_id,
                name=series.name,
                level=series.level,
                units=_units(values, _base(index, frequency, series.level)),
                seasonally_adjusted=adjusted,
                observations=[
                    PricePoint(
                        period=p,
                        value=values[p],
                        change_previous=change(values, p, 1),
                        change_year=change(values, p, per_year),
                        standard_error=series.values[p].standard_error,
                        note=series.values[p].note,
                    )
                    for p in reversed(periods)
                ],
                citation=_citation(
                    index,
                    f"{series.name} ({series.place_id}), {frequency}",
                    adjusted,
                    when,
                ),
            )
        )
    if not results:
        raise NotFound(" ".join(warnings))
    if total > constants.MAX_OBSERVATIONS:
        raise InvalidInput(
            f"That is {total:,} observations; the limit is "
            f"{constants.MAX_OBSERVATIONS:,}. Ask for fewer places or periods."
        )
    if seasonally_adjusted and not adjusted:
        warnings.append(f"FHFA does not adjust the {index} index for season.")
    return PricesResult(
        index=index,
        index_description=INDEXES[index].description,
        frequency=frequency,
        places=results,
        note=COMPUTED,
        warnings=warnings,
        provenance=_provenance(
            when,
            cached,
            f"At most {constants.MAX_PLACES} places and "
            f"{constants.MAX_OBSERVATIONS:,} observations per call.",
        ),
    )


def resolve_quarter(period: str | None) -> str | None:
    period = check_period(period, "quarterly")
    if period and len(period) == 4:
        raise InvalidInput(f"Give a quarter, such as {period}-Q3.")
    return period


async def rank_places(
    level: Level,
    index: IndexName,
    period: str | None,
    rank_by: RankBy,
    order: Literal["highest", "lowest"],
    limit: int,
    seasonally_adjusted: bool,
) -> RankingResult:
    period = resolve_quarter(period)
    if not 1 <= limit <= constants.MAX_RANKED:
        raise InvalidInput(f"limit goes from 1 to {constants.MAX_RANKED}.")
    adjusted = uses_adjusted(index, seasonally_adjusted)
    master, when, cached = await _load()
    available = _places(master, index, "quarterly")
    levels = {
        i: s.index(adjusted)
        for i, s in available.items()
        if s.level == LEVELS[level] and i != "USA"
    }
    if period is None:
        period = max((p for values in levels.values() for p in values), default=None)
        if period is None:
            raise UpstreamError(f"The FHFA file has no {index} index by {level}.")

    def row(place_id: str, values: dict[str, float]) -> RankedPlace:
        noted = available[place_id].values.get(period)
        return RankedPlace(
            rank=0,
            place_id=place_id,
            name=available[place_id].name,
            change_quarter=change(values, period, 1),
            change_year=change(values, period, 4),
            change_five_years=change(values, period, 20),
            note=noted.note if noted else None,
        )

    column = f"change_{rank_by}"
    rows = [row(i, values) for i, values in levels.items()]
    rows = [r for r in rows if getattr(r, column) is not None]
    if not rows:
        raise NotFound(f"No {index} change by {level} for {period}.")
    rows.sort(key=lambda r: (-getattr(r, column), r.name))
    for number, ranked in enumerate(rows, start=1):
        ranked.rank = number
    usa = available.get("USA")
    return RankingResult(
        index=index,
        period=period,
        seasonally_adjusted=adjusted,
        ranked_by=column,
        places_ranked=len(rows),
        rows=rows[:limit] if order == "highest" else rows[::-1][:limit],
        united_states=row("USA", usa.index(adjusted)) if usa else None,
        note=COMPUTED
        + (
            " The District of Columbia is ranked with the states."
            if level == "state"
            else ""
        ),
        citation=_citation(index, f"by {level}, {period}", adjusted, when),
        provenance=_provenance(
            when, cached, f"At most {constants.MAX_RANKED} places per call."
        ),
    )
