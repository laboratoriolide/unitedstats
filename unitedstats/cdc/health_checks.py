"""Reads the CDC figures on the health of adults again for check_answer."""

from typing import get_args

from unitedstats.answer_check.reading import pick, split_id
from unitedstats.answer_check.schemas import ReadObservation, ReadSeries, Wanted
from unitedstats.cdc import county_health, health
from unitedstats.cdc.constants import NATION
from unitedstats.cdc.health_measures import (
    COUNTY_CODES,
    FIRST_YEAR,
    QUESTIONS,
    CountyMeasure,
    RateType,
    StateMeasure,
)
from unitedstats.cdc.health_schemas import CountyHealthRow, StateHealthRow
from unitedstats.core.models import Provenance

Read = tuple[ReadSeries, list[Provenance]]
RATES: dict[bool, RateType] = {False: "Crude", True: "Age-adjusted"}


def _note(
    first: str, rows: list[StateHealthRow] | list[CountyHealthRow], wanted: Wanted
) -> str:
    """With the interval of each year cited.

    check_answer takes a margin of error for one at the 90 percent level. These
    intervals are at 95 percent, and not symmetric.
    """
    intervals = [
        f"{row.low} to {row.high} in {row.year}"
        for row in rows
        if row.year in wanted.periods and row.low is not None
    ]
    if not intervals:
        return first
    return f"{first} Give the 95 percent confidence interval: {'; '.join(intervals)}."


async def read_state(rest: str, wanted: Wanted, adjusted: bool = False) -> Read:
    name, place = split_id(rest, 2, "'health/obesity/Texas'")
    chosen = pick(name, QUESTIONS, "measure of state health")
    measure: StateMeasure = next(m for m in get_args(StateMeasure) if m == chosen)
    rate_type = RATES[adjusted]
    result = await health.get_state_health(
        measure, [place], None, rate_type, str(FIRST_YEAR)
    )
    state = result.rows[0].state
    nation = state == health.MEDIAN_NAME
    note = health.NOT_NATIONAL if nation else f"This is the {rate_type} percentage."
    series = ReadSeries(
        {
            row.year: ReadObservation(
                row.percent, footnotes=(row.reason,) if row.reason else ()
            )
            for row in result.rows
        },
        units=result.units,
        place=NATION if nation else state,
        note=_note(note, result.rows, wanted),
    )
    return series, [result.provenance]


async def read_county(rest: str, wanted: Wanted, adjusted: bool = False) -> Read:
    name, place = split_id(rest, 2, "'county-health/obesity/Harris County, Texas'")
    chosen = pick(name, COUNTY_CODES, "measure of county health")
    measure: CountyMeasure = next(m for m in get_args(CountyMeasure) if m == chosen)
    result = await county_health.get_county_health([place], [measure], RATES[adjusted])
    row = result.rows[0]
    note = f"This is the {result.rate_type} percentage, from a model."
    series = ReadSeries(
        {row.year: ReadObservation(row.percent)},
        units=result.units[measure],
        place=row.place,
        note=_note(note, result.rows, wanted),
    )
    return series, [result.provenance]
