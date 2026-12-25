"""National monthly rates of births and deaths, from Vital Statistics Early Release."""

from typing import Literal

from unitedstats.cdc.client import (
    Request,
    Window,
    chosen_or,
    cite,
    fetch,
    keep,
    number,
    text,
    window,
)
from unitedstats.cdc.constants import EARLY, BirthTopic, Cause, Race
from unitedstats.cdc.schemas import RateResult, RateRow

Span = Literal["12-month", "1-month"]
Kind = Literal["infant", "maternal"]
NEWEST = 12

PROVISIONAL = (
    "Provisional: CDC revises these figures, and the newest months are the least "
    "complete."
)
ONE_MONTH = (
    "One-month rates are multiplied by 12 to read as yearly ones, and they move with "
    "the seasons. Compare a month with the same month of another year."
)
TWELVE_MONTHS = (
    "Each rate covers the 12 months that end in `month`. For a calendar year, use its "
    "December."
)
AGE_ADJUSTED = (
    "Death rates are adjusted for age to the 2000 US population, so they are not deaths "
    "divided by population. Only use them to compare."
)
OVERLAP = (
    "Do not add causes. Drug overdose, firearm and fall deaths are also counted under "
    "unintentional injuries, suicide or homicide."
)


def resolve(
    group: str,
    chosen: dict[str, list[str]],
    races: list[Race] | None,
    span: Span,
    start: str | None,
    end: str | None,
) -> tuple[Request, Window]:
    filters = {
        "group": [group],
        **chosen,
        "time_period": [f"{span} period"],
        "race_and_hispanic_origin": chosen_or(races, "All races and origins"),
    }
    return Request(EARLY, filters), window(start, end, "month", NEWEST)


def resolve_births(
    topics: list[BirthTopic] | None,
    races: list[Race] | None,
    span: Span,
    start: str | None,
    end: str | None,
) -> tuple[Request, Window]:
    chosen = {"natality_topic": chosen_or(topics, "General Fertility Rates")}
    return resolve("Natality", chosen, races, span, start, end)


def resolve_deaths(
    causes: list[Cause] | None,
    races: list[Race] | None,
    span: Span,
    start: str | None,
    end: str | None,
) -> tuple[Request, Window]:
    chosen = {"indicator": chosen_or(causes, "All causes")}
    return resolve("Mortality", chosen, races, span, start, end)


def resolve_infant_maternal(
    kind: Kind, start: str | None, end: str | None
) -> tuple[Request, Window]:
    return resolve(f"{kind.title()} Mortality", {}, None, "12-month", start, end)


async def get_rates(
    resolved: tuple[Request, Window], warnings: list[str]
) -> RateResult:
    request, chosen = resolved
    raw, provenance = await fetch(request)
    found = [
        RateRow(
            month=text(row, "year_and_month")[:7],
            topic=text(row, "natality_topic"),
            indicator=text(row, "indicator"),
            race=text(row, "race_and_hispanic_origin"),
            rate=number(row, "rate"),
            unit=text(row, "unit"),
            flag=row.get("flag"),
        )
        for row in raw
    ]
    found.sort(key=lambda r: (r.topic, r.indicator, r.race))
    rows = keep([(r.month, r.indicator, r) for r in found], chosen, EARLY)
    return RateResult(
        rows=rows,
        units="; ".join(dict.fromkeys(r.unit for r in rows)),
        provisional=True,
        citation=cite(EARLY, rows[0].month, provenance),
        warnings=warnings,
        provenance=provenance,
    )


def birth_warnings(span: Span) -> list[str]:
    return [PROVISIONAL, ONE_MONTH if span == "1-month" else TWELVE_MONTHS]


def death_warnings(causes: list[Cause] | None, span: Span) -> list[str]:
    several = causes is not None and len(causes) > 1
    return [*birth_warnings(span), AGE_ADJUSTED, *([OVERLAP] if several else [])]


def infant_maternal_warnings(kind: Kind) -> list[str]:
    warnings = [PROVISIONAL, TWELVE_MONTHS]
    if kind == "infant":
        warnings.append(
            "The units differ between rows: per 1,000 or per 100,000 live births."
        )
    return warnings
