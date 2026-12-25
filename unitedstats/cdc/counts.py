"""Counts of births and deaths by state."""

from calendar import month_name, monthrange
from collections.abc import Collection
from typing import Literal

from unitedstats.cdc.client import (
    Request,
    Window,
    chosen_or,
    cite,
    count,
    fetch,
    keep,
    number,
    places,
    text,
    window,
)
from unitedstats.cdc.constants import (
    COUNTS,
    DEATHS,
    LEADING,
    NATION,
    NYC,
    PUERTO_RICO,
    STATES,
    FinalCause,
)
from unitedstats.cdc.rates import AGE_ADJUSTED, PROVISIONAL, Span
from unitedstats.cdc.schemas import (
    CountResult,
    CountRow,
    DeathsResult,
    DeathsRow,
    LeadingResult,
    LeadingRow,
)
from unitedstats.core.errors import InvalidInput, UpstreamError

Measure = Literal["births", "deaths", "infant deaths"]
Frequency = Literal["month", "year"]
INDICATORS = {
    "births": "Number of Live Births",
    "deaths": "Number of Deaths",
    "infant deaths": "Number of Infant Deaths",
}
COUNT_PLACES = (NATION, *STATES, PUERTO_RICO)
SPANS = {"1-month": "Monthly", "12-month": "12 Month-ending"}
MONTHS = {name: number_ for number_, name in enumerate(month_name) if name}
LATE_REPORTS = "Reports take weeks to arrive, so the last two months or so are too low."
LEADING_UNITS = "deaths, and deaths per 100,000 people"
LEADING_WARNINGS = [
    AGE_ADJUSTED,
    (
        "The causes are the ten that led nationally in 2017. In another year or in one "
        "state, a cause not listed here can rank higher."
    ),
    "CLRD means chronic lower respiratory diseases.",
]


def count_warnings(measure: Measure, states: Collection[str]) -> list[str]:
    warnings = [
        PROVISIONAL,
        "Counted by where people live, not by where the birth or death happened.",
    ]
    if NATION in states:
        warnings.append(
            "National births and deaths are rounded to the nearest thousand and infant "
            "deaths to the nearest hundred. They leave out Puerto Rico."
        )
    if measure == "births" and "New York" in states:
        # New York's health department counts 202,667 births in 2023, and this dataset
        # 112,134. The states fall short of the nation by about the same number.
        # health.ny.gov/statistics/vital_statistics/2023/table05.htm, read 2026-12-24.
        warnings.append(
            "New York's births here leave out New York City, and this dataset has no "
            "row for the city. Do not present them as the whole state or rank it by "
            "them. census_get_population has yearly births for the whole state."
        )
    return warnings


def death_warnings(states: Collection[str]) -> list[str]:
    warnings = [
        PROVISIONAL,
        (
            "Counted by where the death happened, not by where the person lived. Totals "
            "differ a little from CDC's figures for residents."
        ),
        (
            "The columns overlap: a death with both COVID-19 and pneumonia is in both. "
            "Do not add them."
        ),
    ]
    if "New York" in states:
        warnings.append(
            "The New York row leaves out New York City, which has its own row. Add the "
            "two for the whole state."
        )
    if PUERTO_RICO in states:
        warnings.append("The United States total does not include Puerto Rico.")
    return warnings


def resolve_counts(
    measure: Measure,
    states: list[str] | None,
    span: Span,
    start: str | None,
    end: str | None,
) -> tuple[Request, Window]:
    names = places(states, COUNT_PLACES)
    if names != [NATION] and (measure == "infant deaths" or span == "12-month"):
        raise InvalidInput(
            "CDC publishes infant deaths and 12-month totals for the United States "
            "only. By state, ask for births or deaths with span '1-month'."
        )
    filters = {
        "indicator": [INDICATORS[measure]],
        "period": [SPANS[span]],
        "state": [name.upper() for name in names],
    }
    return Request(COUNTS, filters), window(start, end, "month", 12)


async def get_counts(
    measure: Measure,
    states: list[str] | None,
    span: Span,
    start: str | None,
    end: str | None,
) -> CountResult:
    request, chosen = resolve_counts(measure, states, span, start, end)
    raw, provenance = await fetch(request)
    names = {name.upper(): name for name in COUNT_PLACES}
    found = []
    for row in raw:
        month = MONTHS.get(text(row, "month"))
        if month is None:
            raise UpstreamError(f"CDC sent {row['month']!r} as a month.")
        found.append(
            CountRow(
                month=f"{text(row, 'year')}-{month:02d}",
                state=names[text(row, "state")],
                count=count(row, "data_value"),
            )
        )
    found.sort(key=lambda r: r.state)
    rows = keep([(r.month, r.state, r) for r in found], chosen, COUNTS)
    newest = max(r.month for r in found)
    warnings = [
        f"The newest month in this dataset is {newest}. Do not present it as current.",
        *count_warnings(measure, {r.state for r in rows}),
    ]
    return CountResult(
        rows=rows,
        units=measure,
        provisional=True,
        citation=cite(COUNTS, rows[0].month, provenance),
        warnings=warnings,
        provenance=provenance,
    )


def resolve_deaths(
    states: list[str] | None,
    frequency: Frequency,
    start: str | None,
    end: str | None,
) -> tuple[Request, Window]:
    names = places(states, (NATION, *STATES, NYC, PUERTO_RICO))
    if "New York" in names and NYC not in names:
        names.append(NYC)
    filters = {"group": [f"By {frequency.title()}"], "state": names}
    return Request(DEATHS, filters), window(start, end, frequency, 12)


def is_over(row: DeathsRow) -> bool:
    year, month, day = map(int, row.through.split("-"))
    if len(row.period) == 4:
        return (month, day) == (12, 31)
    return day == monthrange(year, month)[1]


async def get_deaths(
    states: list[str] | None,
    frequency: Frequency,
    start: str | None,
    end: str | None,
) -> DeathsResult:
    request, chosen = resolve_deaths(states, frequency, start, end)
    raw, provenance = await fetch(request)
    found = []
    for row in raw:
        period = text(row, "year")
        if frequency == "month":
            period += f"-{int(text(row, 'month')):02d}"
        found.append(
            DeathsRow(
                period=period,
                state=text(row, "state"),
                through=text(row, "end_date")[:10],
                deaths=count(row, "total_deaths"),
                covid_19=count(row, "covid_19_deaths"),
                pneumonia=count(row, "pneumonia_deaths"),
                influenza=count(row, "influenza_deaths"),
            )
        )
    found.sort(key=lambda r: r.state)
    rows = keep([(r.period, r.state, r) for r in found], chosen, DEATHS)
    as_of = max(text(row, "data_as_of")[:10] for row in raw)
    warnings = [
        f"These are the deaths CDC had received by {as_of}. {LATE_REPORTS}",
        *death_warnings({r.state for r in rows}),
    ]
    warnings += [
        f"{period} is not over: it is counted through {through}."
        for period, through in dict.fromkeys(
            (r.period, r.through) for r in rows if not is_over(r)
        )
    ]
    return DeathsResult(
        rows=rows,
        units="deaths",
        provisional=True,
        citation=cite(DEATHS, as_of, provenance),
        warnings=warnings,
        provenance=provenance,
    )


def resolve_leading(
    states: list[str] | None,
    causes: list[FinalCause] | None,
    start: str | None,
    end: str | None,
) -> tuple[Request, Window]:
    filters = {"state": places(states, (NATION, *STATES))}
    if causes is not None:
        filters["cause_name"] = chosen_or(causes, "")
    return Request(LEADING, filters), window(start, end, "year", 1)


async def get_leading(
    states: list[str] | None,
    causes: list[FinalCause] | None,
    start: str | None,
    end: str | None,
) -> LeadingResult:
    request, chosen = resolve_leading(states, causes, start, end)
    raw, provenance = await fetch(request)
    found = [
        LeadingRow(
            year=text(row, "year"),
            state=text(row, "state"),
            cause=text(row, "cause_name"),
            deaths=count(row, "deaths"),
            age_adjusted_rate=number(row, "aadr"),
        )
        for row in raw
    ]
    found.sort(key=lambda r: (r.state, -(r.deaths or 0), r.cause))
    rows = keep([(r.year, r.state, r) for r in found], chosen, LEADING)
    return LeadingResult(
        rows=rows,
        units=LEADING_UNITS,
        provisional=False,
        citation=cite(LEADING, rows[0].year, provenance),
        warnings=[
            (
                f"This dataset ends in {max(r.year for r in found)}. Do not present its "
                "newest year as current."
            ),
            *LEADING_WARNINGS,
        ],
        provenance=provenance,
    )
