"""Death rates by cause and state. CDC gives each state a column of its own."""

from typing import Literal

from unitedstats.cdc.client import (
    Request,
    Window,
    chosen_or,
    cite,
    fetch,
    keep,
    number,
    places,
    text,
    window,
)
from unitedstats.cdc.constants import NATION, STATE_RATES, STATES, Cause
from unitedstats.cdc.rates import AGE_ADJUSTED, OVERLAP, PROVISIONAL
from unitedstats.cdc.schemas import StateRateResult, StateRateRow

Span = Literal["12-month", "3-month"]
RateType = Literal["Age-adjusted", "Crude"]
SPANS = {"12-month": "12 months ending with quarter", "3-month": "3-month period"}


def column(state: str) -> str:
    if state == NATION:
        return "rate_overall"
    return "rate_" + state.lower().replace(" ", "_")


def resolve(
    states: list[str] | None,
    causes: list[Cause] | None,
    rate_type: RateType,
    span: Span,
    start: str | None,
    end: str | None,
) -> tuple[Request, Window, list[str]]:
    everywhere = (NATION, *STATES)
    names = places(everywhere if states is None else states, everywhere)
    filters: dict[str, list[str]] = {
        "cause_of_death": chosen_or(causes, "All causes"),
        "rate_type": [rate_type],
        "time_period": [SPANS[span]],
    }
    # Causes that need an investigation are blank in the newest quarters.
    request = Request(
        STATE_RATES,
        filters,
        tuple(column(name) for name in names),
        needs="rate_overall",
    )
    return request, window(start, end, "quarter", 1), names


def units(rate_type: RateType) -> str:
    return f"deaths per 100,000 people, {rate_type.lower()}"


def rate_warnings(
    causes: list[Cause] | None, rate_type: RateType, span: Span
) -> list[str]:
    warnings = [
        PROVISIONAL,
        # cdc.gov/nchs/nvss/vsrr/mortality-technical-notes.htm, read 2026-12-24.
        (
            "CDC archived this dataset on 2026-11-18 and no longer updates it. For newer "
            "national rates use cdc_get_death_rates, and do not mix the two: they give "
            "different rates for the same months. Compare a state with the United States "
            "row here."
        ),
    ]
    if rate_type == "Age-adjusted":
        warnings.append(AGE_ADJUSTED)
    if causes is not None and len(set(causes)) > 1:
        warnings.append(OVERLAP)
    if span == "3-month":
        warnings.append("Three-month rates are yearly rates and move with the seasons.")
    return warnings


async def get_state_rates(
    states: list[str] | None,
    causes: list[Cause] | None,
    rate_type: RateType,
    span: Span,
    start: str | None,
    end: str | None,
) -> StateRateResult:
    request, chosen, names = resolve(states, causes, rate_type, span, start, end)
    raw, provenance = await fetch(request)
    found = [
        StateRateRow(
            quarter=text(row, "year_and_quarter").replace(" ", "-"),
            state=name,
            cause=text(row, "cause_of_death"),
            rate=number(row, column(name)),
        )
        for row in raw
        for name in names
    ]
    found.sort(key=lambda r: (r.cause, r.state))
    rows = keep([(r.quarter, r.cause, r) for r in found], chosen, STATE_RATES)
    warnings = rate_warnings(causes, rate_type, span)
    if any(r.rate is None for r in rows):
        warnings.append("CDC published no rate where it is null.")
    return StateRateResult(
        rows=rows,
        units=units(rate_type),
        provisional=True,
        citation=cite(STATE_RATES, rows[0].quarter, provenance),
        warnings=warnings,
        provenance=provenance,
    )
