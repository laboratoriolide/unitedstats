"""Health conditions and habits of adults by state, from CDC's telephone survey.

The Behavioral Risk Factor Surveillance System (BRFSS) asks adults about their health,
and each state runs it. One dataset has the crude percentages, also by group of adults,
and another has the ones adjusted for age.
"""

from collections.abc import Sequence
from typing import NamedTuple

from unitedstats.cdc import client
from unitedstats.cdc.client import Request, Row, Window, fetch, number, text, window
from unitedstats.cdc.constants import NATION, PUERTO_RICO, STATES, Dataset
from unitedstats.cdc.health_measures import (
    FIRST_YEAR,
    GROUPS,
    MEASURED_OBESITY,
    NOTICE,
    QUESTIONS,
    RATE_TYPES,
    Group,
    Question,
    RateType,
    StateMeasure,
    units,
)
from unitedstats.cdc.health_schemas import StateHealthResult, StateHealthRow
from unitedstats.core.errors import InvalidInput, NotFound
from unitedstats.core.models import Provenance

# CDC's row for the median of the 50 states and DC, and the name it has here.
MEDIAN = "All States and DC (median) **"
MEDIAN_NAME = "Median of the states and DC"
PLACES = [*STATES, PUERTO_RICO, "Guam", "Virgin Islands"]
MAX_ROWS = 700

SELF_REPORTED = (
    "From CDC's telephone survey of adults aged 18 and over (BRFSS). It is what people "
    "say of themselves, not an examination, and it leaves out children and teenagers."
)
BREAK = (
    "The survey is read here from 2011 on. Do not compare it with earlier years: CDC "
    "changed the weights and added cell phones in 2011."
)
INTERVALS = (
    "Give the 95 percent confidence interval, low to high, with each figure. Before "
    "saying that one state or year is above another, use calc_difference_test: give half "
    "the width of each interval as its margin, and margins_confidence_level 95."
)
NOT_NATIONAL = (
    "CDC gives no national percentage in this survey. The figure for the country is the "
    "median of the 50 states and DC, without an interval: call it the median state, not "
    "the U.S. rate. cdc_get_county_health has a modelled figure for the United States."
)


class Asked(NamedTuple):
    request: Request
    window: Window
    # The places named by the caller. Empty for every state.
    named: list[str]


def resolve(
    measure: StateMeasure,
    states: Sequence[str] | None = None,
    by: Group | None = None,
    rate_type: RateType = "Crude",
    start: str | None = None,
    end: str | None = None,
) -> Asked:
    if by and rate_type != "Crude":
        raise InvalidInput("CDC adjusts for age only the figure for all adults.")
    chosen = window(start, end, "year", 1)
    if chosen.end and chosen.end < str(FIRST_YEAR):
        raise NotFound(f"This survey is read here from {FIRST_YEAR} on. {BREAK}")
    named = [] if states is None else client.places(states, [NATION, *PLACES])
    if NATION in named and (by or rate_type != "Crude"):
        raise InvalidInput(
            "CDC gives the median of the states only as a crude percentage of all "
            "adults. Name states instead."
        )
    asked: Question = QUESTIONS[measure]
    listed = [MEDIAN if name == NATION else name for name in named]
    request = Request(
        RATE_TYPES[rate_type][0],
        {
            "questionid": list(asked.codes),
            "responseid": [asked.answer],
            "break_out_category": [GROUPS[by]],
            "locationdesc": listed or [*STATES, MEDIAN],
        },
    )
    return Asked(request, chosen, named)


def _keep(rows: list[Row], chosen: Window, measure: str) -> list[Row]:
    """The years asked for, or else the newest."""
    have = sorted({text(row, "year") for row in rows})
    if not have:
        raise NotFound(f"CDC has no figures on {measure} for that request.")
    start, end = chosen.start, chosen.end
    if start is None and end is None:
        start = have[-1]
    kept = [r for r in rows if (start or "") <= r["year"] <= (end or have[-1])]
    if not kept:
        raise NotFound(
            f"CDC has no figures on {measure} for those years. It has: "
            f"{', '.join(have)}."
        )
    if len(kept) > MAX_ROWS:
        raise InvalidInput(
            f"That is {len(kept)} rows, and the limit is {MAX_ROWS}. Ask for fewer "
            "years or states."
        )
    return kept


def _rounded(row: Row, field: str) -> float | None:
    # CDC sends 24.959999999999997 for 24.96. Its figures have at most four decimals.
    value = number(row, field)
    return None if value is None else round(value, 6)


def _row(row: Row) -> StateHealthRow:
    place = text(row, "locationdesc")
    return StateHealthRow(
        year=text(row, "year"),
        state=MEDIAN_NAME if place == MEDIAN else place,
        group=text(row, "break_out"),
        percent=_rounded(row, "data_value"),
        low=_rounded(row, "confidence_limit_low"),
        high=_rounded(row, "confidence_limit_high"),
        reason=row.get("data_value_footnote"),
    )


def static_warnings(
    measure: StateMeasure, by: Group | None, rate_type: RateType, asked: Asked
) -> list[str]:
    """What holds whatever the figures are, so that the scripts can say it too."""
    crude = rate_type == "Crude"
    warnings = [
        SELF_REPORTED,
        "These are crude percentages: the share of adults who have it. States differ "
        "in age, which matters for most conditions. To compare them as if they had the "
        "same ages, ask for rate_type 'Age-adjusted'."
        if crude
        else "These are adjusted for age, to compare states or years as if their "
        "adults had the same ages. The share of adults who have it is the 'Crude' one.",
        INTERVALS,
    ]
    if crude and not by and (not asked.named or NATION in asked.named):
        warnings.append(NOT_NATIONAL)
    if measure == "obesity":
        warnings.append(MEASURED_OBESITY)
    if asked.window.start or asked.window.end:
        warnings.append(BREAK)
        if len(QUESTIONS[measure].codes) > 1:
            warnings.append(
                "CDC changed this question, or how it counts the answers, between some "
                "of its years. Part of a change over time may come from that."
            )
    if by in ("race", "income"):
        warnings.append(f"CDC's {by} groups are not the same in every year.")
    return warnings


def _gaps(rows: list[StateHealthRow], asked: Asked) -> list[str]:
    wanted = {name for name in asked.named or STATES if name != NATION}
    warnings = []
    for year in sorted({r.year for r in rows}, reverse=True):
        missing = sorted(wanted - {r.state for r in rows if r.year == year})
        if missing:
            warnings.append(
                f"CDC has no {year} figure for {', '.join(missing)}. Say so when "
                "ranking states."
            )
    if any(r.percent is None for r in rows):
        warnings.append(
            "A null is a figure CDC did not publish, for the reason given. It is not zero."
        )
    return warnings


def cite(dataset: Dataset, through: str, provenance: Provenance) -> str:
    return (
        f"Centers for Disease Control and Prevention, {dataset.title}, {dataset.page}, "
        f"data for {through}, retrieved {provenance.queried_at:%Y-%m-%d}."
    )


async def get_state_health(
    measure: StateMeasure,
    states: Sequence[str] | None = None,
    by: Group | None = None,
    rate_type: RateType = "Crude",
    start: str | None = None,
    end: str | None = None,
) -> StateHealthResult:
    asked = resolve(measure, states, by, rate_type, start, end)
    reply = await fetch(asked.request)
    rows = [_row(row) for row in _keep(reply.rows, asked.window, measure)]
    # Within a year from high to low, with what CDC did not publish at the end.
    rows.sort(key=lambda r: (-(r.percent or 0), r.state, r.group))
    rows.sort(key=lambda r: r.year, reverse=True)
    years = sorted({row.year for row in rows})
    return StateHealthResult(
        units=units(measure),
        rate_type=rate_type,
        rows=rows,
        citation=cite(
            asked.request.dataset,
            years[0] if len(years) == 1 else f"{years[0]} to {years[-1]}",
            reply.provenance,
        ),
        warnings=static_warnings(measure, by, rate_type, asked) + _gaps(rows, asked),
        provenance=reply.provenance.model_copy(update={"notice": NOTICE}),
    )
