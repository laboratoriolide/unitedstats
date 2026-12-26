"""Reads CDC figures again for check_answer."""

from collections.abc import Awaitable, Callable, Sequence
from typing import get_args

from unitedstats.answer_check.periods import first_year
from unitedstats.answer_check.reading import pick, read_each, split_id
from unitedstats.answer_check.schemas import (
    Reading,
    ReadObservation,
    ReadSeries,
    Wanted,
)
from unitedstats.cdc import counts, life, rates, state_rates
from unitedstats.cdc.constants import (
    NATION,
    NYC,
    PUERTO_RICO,
    STATES,
    BirthTopic,
    Cause,
    FinalCause,
    Race,
)
from unitedstats.cdc.health_checks import read_county, read_state
from unitedstats.cdc.schemas import DeathsRow, RateResult
from unitedstats.core.errors import InvalidInput, NotFound
from unitedstats.core.models import Provenance

Read = tuple[ReadSeries, list[Provenance]]
Observations = dict[str, ReadObservation]
ALL_RACES = "All races and origins"


def _option[T: str](name: str, options: tuple[T, ...], what: str) -> T:
    chosen = pick(name, options, what)
    return next(option for option in options if option == chosen)


def _start(wanted: Wanted) -> str:
    return f"{first_year(wanted, 2024)}-01"


def _with_years(observations: Observations, last: str) -> Observations:
    """Twelve months, or four quarters, that end in December are the year too."""
    years = {p[:4]: o for p, o in observations.items() if p.endswith(last)}
    return observations | years


def _count(value: int | None) -> ReadObservation:
    return ReadObservation(value, preliminary=True)


async def _counted(
    measure: counts.Measure, span: rates.Span, place: str, wanted: Wanted
) -> Read:
    place = pick(place, (NATION, *STATES, PUERTO_RICO), "place")
    if measure == "births" and place == "New York":
        raise InvalidInput(
            "CDC's births for New York leave out New York City, so they are not the "
            "state's. Use census, 'population/births/New York'."
        )
    result = await counts.get_counts(measure, [place], span, _start(wanted), None)
    observations = {r.month: _count(r.count) for r in result.rows}
    if span == "12-month":
        observations = _with_years(observations, "-12")
    series = ReadSeries(observations, units=measure.capitalize(), place=place)
    return series, [result.provenance]


async def _deaths(column: str, place: str, wanted: Wanted) -> Read:
    place = pick(place, (NATION, *STATES, NYC, PUERTO_RICO), "place")
    observations: Observations = {}
    provenance: list[Provenance] = []
    first = str(first_year(wanted, 2025))
    frequencies: Sequence[tuple[counts.Frequency, str]] = (
        ("year", first),
        ("month", f"{first}-01"),
    )
    for frequency, start in frequencies:
        try:
            result = await counts.get_deaths([place], frequency, start, None)
        except NotFound:
            continue
        provenance.append(result.provenance)
        by_period: dict[str, list[DeathsRow]] = {}
        for row in result.rows:
            by_period.setdefault(row.period, []).append(row)
        for period, rows in by_period.items():
            # New York comes with New York City, which CDC counts apart.
            values = [getattr(row, column) for row in rows]
            total = None if None in values else sum(values)
            covers = None
            if not all(map(counts.is_over, rows)):
                covers = f"the days up to {rows[0].through}"
            observations[period] = _count(total)._replace(partial=covers)
    return ReadSeries(observations, units="Deaths", place=place), provenance


def _rates(result: RateResult, indicator: str, span: rates.Span) -> Read:
    indicator = pick(
        indicator, dict.fromkeys(r.indicator for r in result.rows), "indicator"
    )
    rows = [r for r in result.rows if r.indicator == indicator]
    observations = {
        r.month: ReadObservation(
            r.rate, preliminary=True, footnotes=(r.flag,) if r.flag else ()
        )
        for r in rows
    }
    if span == "12-month":
        observations = _with_years(observations, "-12")
    series = ReadSeries(observations, units=rows[0].unit, place=NATION)
    return series, [result.provenance]


def _race(names: list[str]) -> list[Race]:
    return [_option(names[0] if names else ALL_RACES, get_args(Race), "race")]


async def _birth_rate(rest: str, span: rates.Span, wanted: Wanted) -> Read:
    topic, *more = rest.split("/", 2)
    result = await rates.get_rates(
        rates.resolve_births(
            [_option(topic, get_args(BirthTopic), "topic")],
            _race(more[1:]),
            span,
            _start(wanted),
            None,
        ),
        [],
    )
    known = dict.fromkeys(r.indicator for r in result.rows)
    if not more and len(known) > 1:
        raise InvalidInput(f"Add one of these to {rest!r}: {'; '.join(known)}.")
    # A topic with a single indicator needs no name for it.
    return _rates(result, more[0] if more else next(iter(known)), span)


async def _death_rate(rest: str, span: rates.Span, wanted: Wanted) -> Read:
    name, *more = rest.split("/", 1)
    cause = _option(name, get_args(Cause), "cause")
    resolved = rates.resolve_deaths([cause], _race(more), span, _start(wanted), None)
    return _rates(await rates.get_rates(resolved, []), cause, span)


async def _early(kind: rates.Kind, indicator: str, wanted: Wanted) -> Read:
    resolved = rates.resolve_infant_maternal(kind, _start(wanted), None)
    return _rates(await rates.get_rates(resolved, []), indicator, "12-month")


async def _state_rate(
    rate_type: state_rates.RateType, rest: str, wanted: Wanted
) -> Read:
    name, state = split_id(rest, 2, "'state-death-rate/Suicide/Texas'")
    cause = _option(name, get_args(Cause), "cause")
    start = f"{first_year(wanted, 2023)}-Q1"
    result = await state_rates.get_state_rates(
        [state], [cause], rate_type, "12-month", start, None
    )
    observations = {
        r.quarter: ReadObservation(r.rate, preliminary=True) for r in result.rows
    }
    series = ReadSeries(
        _with_years(observations, "-Q4"),
        units=result.units.capitalize(),
        place=result.rows[0].state,
    )
    return series, [result.provenance]


async def _final(field: str, units: str, rest: str, wanted: Wanted) -> Read:
    name, state = split_id(rest, 2, "'final-deaths/Cancer/Texas'")
    cause = _option(name, get_args(FinalCause), "cause")
    result = await counts.get_leading([state], [cause], "1999", None)
    series = ReadSeries(
        {r.year: ReadObservation(getattr(r, field)) for r in result.rows},
        units=units,
        place=result.rows[0].state,
    )
    return series, [result.provenance]


async def _life(rest: str, wanted: Wanted) -> Read:
    name, *more = rest.split("/", 1)
    place = pick(name, life.EVERYWHERE, "place")
    sex = _option(more[0] if more else "Both sexes", life.SEXES, "sex")
    if place == NATION:
        start = max(life.FIRST_NATION, first_year(wanted, 2018))
        plan = life.resolve_nation([sex], str(start), None)
    else:
        plan = life.resolve_states([place], [sex], str(life.FIRST_STATES), None)
    result = await life.get_life(plan, place != NATION)
    observations = {r.year: ReadObservation(r.life_expectancy) for r in result.rows}
    return ReadSeries(observations, units="Years", place=place), result.provenance


KINDS: dict[str, Callable[[str, Wanted], Awaitable[Read]]] = {
    "deaths": lambda rest, wanted: _deaths("deaths", rest, wanted),
    "covid-19-deaths": lambda rest, wanted: _deaths("covid_19", rest, wanted),
    "pneumonia-deaths": lambda rest, wanted: _deaths("pneumonia", rest, wanted),
    "influenza-deaths": lambda rest, wanted: _deaths("influenza", rest, wanted),
    "births": lambda rest, w: _counted("births", "1-month", rest, w),
    "births-12-month": lambda rest, w: _counted("births", "12-month", rest, w),
    "resident-deaths": lambda rest, w: _counted("deaths", "1-month", rest, w),
    "resident-deaths-12-month": lambda rest, w: _counted("deaths", "12-month", rest, w),
    "infant-deaths": lambda rest, w: _counted("infant deaths", "1-month", rest, w),
    "infant-deaths-12-month": lambda rest, w: _counted(
        "infant deaths", "12-month", rest, w
    ),
    "birth-rate": lambda rest, wanted: _birth_rate(rest, "12-month", wanted),
    "birth-rate-1-month": lambda rest, wanted: _birth_rate(rest, "1-month", wanted),
    "death-rate": lambda rest, wanted: _death_rate(rest, "12-month", wanted),
    "death-rate-1-month": lambda rest, wanted: _death_rate(rest, "1-month", wanted),
    "infant-mortality": lambda rest, wanted: _early("infant", rest, wanted),
    "maternal-mortality": lambda rest, wanted: _early("maternal", rest, wanted),
    "state-death-rate": lambda rest, w: _state_rate("Age-adjusted", rest, w),
    "state-death-rate-crude": lambda rest, w: _state_rate("Crude", rest, w),
    "final-deaths": lambda rest, w: _final("deaths", "Deaths", rest, w),
    "final-death-rate": lambda rest, w: _final(
        "age_adjusted_rate", "Deaths per 100,000 people, age-adjusted", rest, w
    ),
    "life-expectancy": _life,
    "health": read_state,
    "health-age-adjusted": lambda rest, w: read_state(rest, w, adjusted=True),
    "county-health": read_county,
    "county-health-age-adjusted": lambda rest, w: read_county(rest, w, adjusted=True),
}


async def _read(series_id: str, wanted: Wanted) -> Read:
    form = "one of these, a slash and the rest: " + ", ".join(KINDS)
    kind, rest = split_id(series_id, 2, form)
    return await KINDS[pick(kind, KINDS, "kind of CDC series")](rest, wanted)


async def read_series(wanted: dict[str, Wanted]) -> Reading:
    return await read_each(wanted, _read)
