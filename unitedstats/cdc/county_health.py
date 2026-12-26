"""Health conditions and habits of adults by county, from CDC's PLACES project.

PLACES estimates come from a model that joins the answers to the BRFSS survey with
Census figures, because few counties have enough interviews of their own.
"""

import re
from collections.abc import Sequence
from typing import NamedTuple

from unitedstats.bls.counties import COUNTIES
from unitedstats.cdc.client import Request, Row, fetch, number, text
from unitedstats.cdc.constants import NATION, STATES
from unitedstats.cdc.health import cite
from unitedstats.cdc.health_measures import (
    COUNTY_CODES,
    MEASURED_OBESITY,
    NOTICE,
    PLACES,
    RATE_TYPES,
    CountyMeasure,
    RateType,
    units,
)
from unitedstats.cdc.health_schemas import CountyHealthResult, CountyHealthRow
from unitedstats.census.constants import STATE_FIPS
from unitedstats.census.small_area import plain
from unitedstats.core.arguments import rows_to_keep
from unitedstats.core.errors import InvalidInput, NotFound

NATION_CODE = "59"
MAX_ROWS = 600
DEFAULT: list[CountyMeasure] = [
    "obesity",
    "smoking",
    "diabetes",
    "high_blood_pressure",
    "depression",
]
MEASURE_OF = {code: name for name, code in COUNTY_CODES.items()}
STATE_OF = {code: name for name, code in STATE_FIPS.items()}
# With the nation, and the two places that the BLS list of counties leaves out.
NAMES = {
    **{
        code: f"{name}, {STATE_OF[code[:2]]}"
        for code, name in COUNTIES.items()
        if STATE_OF.get(code[:2]) in STATES
    },
    "11001": "District of Columbia",
    "15005": "Kalawao County, Hawaii",
    NATION_CODE: NATION,
}
# What a name can end with, once it has no spaces.
KINDS = r"(?:county|parish|borough|censusarea|municipality|city)$"
GROUP = re.compile(r"all counties(?: in (.+))?", re.IGNORECASE)

MODELLED = (
    "PLACES figures are estimates from a model, not a count or a survey of each county. "
    "CDC says not to use them to judge the effect of local health programs or policies, "
    "nor to follow a county over time."
)
SURVEYED = (
    "They rest on what adults aged 18 and over say of themselves in a telephone survey, "
    "and leave out children and teenagers."
)
INTERVALS = (
    "Give the 95 percent confidence interval, low to high, with each figure. Do not say "
    "that one county is above another where the intervals overlap. Do not use "
    "calc_difference_test: these estimates share a model, and it takes them for "
    "independent."
)
KENTUCKY = (
    "Kentucky and Pennsylvania have no figures for 2023, because the survey did not get "
    "enough answers there. Of the measures here, their counties have only short_sleep, "
    "which is for 2022."
)
CONNECTICUT = "Connecticut has nine planning regions here instead of its old counties."
ABSENT = (KENTUCKY, CONNECTICUT)


class Asked(NamedTuple):
    request: Request
    measures: list[CountyMeasure]
    # The codes of the places named by the caller. Empty for a whole group.
    codes: list[str]


def _by_name() -> dict[str, list[str]]:
    """'harriscounty,texas' and 'harris,texas' -> the codes of the counties."""
    found: dict[str, list[str]] = {}
    for code, name in NAMES.items():
        county, comma, state = plain(name).partition(",")
        short = re.sub(KINDS, "", county) if comma else county
        for given in {county + comma + state, short + comma + state}:
            found.setdefault(given, []).append(code)
    return found


CODES = _by_name()


def _code(place: str) -> str:
    if place.strip() in NAMES:
        return place.strip()
    name = plain(place)
    found = CODES.get(name, [])
    if len(found) == 1:
        return found[0]
    start, _, state = name.partition(",")
    # Baltimore is a county and a city, and many states have a Franklin County.
    near = found or [
        code
        for code, full in NAMES.items()
        if start and plain(full).startswith(start) and plain(full).endswith(state)
    ]
    if name in map(plain, STATES):
        hint = "cdc_get_state_health has the states."
    elif near:
        hint = f"Did you mean {'; '.join(NAMES[code] for code in near[:8])}?"
    else:
        hint = "Write a county as 'Harris County, Texas'."
    raise InvalidInput(f"PLACES has no one county {place!r}. {hint}")


def resolve(
    geographies: Sequence[str] | None = None,
    measures: Sequence[CountyMeasure] | None = None,
    rate_type: RateType = "Crude",
    rank_by: CountyMeasure | None = None,
) -> Asked:
    if measures is not None and not measures:
        raise InvalidInput("Give at least one measure, or leave measures out.")
    chosen = list(dict.fromkeys(measures or ([rank_by] if rank_by else DEFAULT)))
    if rank_by and rank_by not in chosen:
        raise InvalidInput(f"Add {rank_by!r} to measures to rank by it.")
    given = [NATION] if geographies is None else list(geographies)
    if not given:
        raise InvalidInput("Give at least one place, or leave geographies out.")
    filters = {
        "measureid": [COUNTY_CODES[name] for name in chosen],
        "datavaluetypeid": [RATE_TYPES[rate_type][1]],
    }
    group = GROUP.fullmatch(given[0].strip())
    if group is None:
        codes = list(dict.fromkeys(_code(place) for place in given))
        return Asked(Request(PLACES, filters | {"locationid": codes}), chosen, codes)
    if len(given) > 1:
        raise InvalidInput("Ask for a group of counties on its own.")
    if group[1] is None:
        # The nation is the row without the name of a county.
        return Asked(Request(PLACES, filters, needs="locationname"), chosen, [])
    state = {name.lower(): name for name in STATES}.get(group[1].strip().lower())
    if state is None:
        raise InvalidInput(f"Unknown state {group[1]!r}. Write its full name.")
    return Asked(Request(PLACES, filters | {"statedesc": [state]}), chosen, [])


def _row(row: Row) -> CountyHealthRow:
    code = text(row, "locationid")
    return CountyHealthRow(
        fips=code,
        # CDC's own names lack "County", and some have a broken accent.
        place=NAMES.get(code, code),
        measure=MEASURE_OF[text(row, "measureid")],
        year=text(row, "year"),
        percent=number(row, "data_value"),
        low=number(row, "low_confidence_limit"),
        high=number(row, "high_confidence_limit"),
    )


def static_warnings(asked: Asked, rate_type: RateType) -> list[str]:
    """What holds whatever the figures are, so that the scripts can say it too."""
    warnings = [
        MODELLED,
        SURVEYED,
        "These are crude percentages: the share of adults who have it. To compare "
        "counties as if they had the same ages, ask for rate_type 'Age-adjusted'."
        if rate_type == "Crude"
        else "These are adjusted for age, to compare counties as if their adults had "
        "the same ages. The share of adults who have it is the 'Crude' one.",
        INTERVALS,
    ]
    if not asked.codes or len(asked.codes) > 1:
        warnings.append(
            "CDC advises against ranking counties by overall health. One measure at a "
            "time can be compared, with its intervals."
        )
    if "obesity" in asked.measures:
        warnings.append(MEASURED_OBESITY)
    states = {code[:2] for code in asked.codes}
    listed = asked.request.filters.get("statedesc", [])
    every = not asked.codes and not listed
    if every or states & {"21", "42"} or {"Kentucky", "Pennsylvania"} & set(listed):
        warnings.append(KENTUCKY)
    if every or "09" in states or "Connecticut" in listed:
        warnings.append(CONNECTICUT)
    return warnings


def _gaps(rows: list[CountyHealthRow], asked: Asked) -> list[str]:
    warnings = []
    found = {(r.fips, r.measure) for r in rows}
    for name in asked.measures:
        missing = [NAMES[c] for c in asked.codes if (c, name) not in found]
        if missing:
            warnings.append(f"CDC has no figure on {name} for {'; '.join(missing)}.")
    if any(r.percent is None for r in rows):
        warnings.append(
            "A null is a figure CDC withholds, because fewer than 50 adults live there. "
            "It is not zero."
        )
    if len({r.year for r in rows}) > 1:
        warnings.append("The measures are not all for the same year.")
    return warnings


async def get_county_health(
    geographies: Sequence[str] | None = None,
    measures: Sequence[CountyMeasure] | None = None,
    rate_type: RateType = "Crude",
    rank_by: CountyMeasure | None = None,
    top: int | None = None,
    lowest: bool = False,
) -> CountyHealthResult:
    keep = rows_to_keep(rank_by, top, lowest, CountyMeasure)
    asked = resolve(geographies, measures, rate_type, rank_by)
    reply = await fetch(asked.request)
    rows = sorted((_row(row) for row in reply.rows), key=lambda r: (r.fips, r.measure))
    if rank_by:
        have = {r.fips for r in rows if r.measure == rank_by and r.percent is not None}
        rows = [r for r in rows if r.fips in have]
    if not rows:
        why = [w for w in static_warnings(asked, rate_type) if w in ABSENT]
        raise NotFound(" ".join(["PLACES has no figures for that request.", *why]))
    total = len({r.fips for r in rows})
    if rank_by:
        rows = _rank(rows, rank_by, lowest, keep)
    if len(rows) > MAX_ROWS:
        raise InvalidInput(
            f"That is {len(rows)} figures, and the limit is {MAX_ROWS}. Ask for one "
            "state or fewer measures, or use rank_by to get the first counties only."
        )
    years = sorted({r.year for r in rows})
    return CountyHealthResult(
        units={name: units(name) for name in asked.measures},
        rate_type=rate_type,
        rows=rows,
        total_places=total,
        citation=cite(PLACES, " and ".join(years), reply.provenance),
        warnings=static_warnings(asked, rate_type) + _gaps(rows, asked),
        provenance=reply.provenance.model_copy(update={"notice": NOTICE}),
    )


def _rank(
    rows: list[CountyHealthRow], rank_by: CountyMeasure, lowest: bool, keep: int
) -> list[CountyHealthRow]:
    """Every figure of the first counties, in the order of one measure."""
    sign = 1 if lowest else -1
    valued = sorted(
        (sign * r.percent, r.fips)
        for r in rows
        if r.measure == rank_by and r.percent is not None
    )
    place = {fips: n for n, (_, fips) in enumerate(valued[:keep])}
    kept = [r for r in rows if r.fips in place]
    return sorted(kept, key=lambda r: (place[r.fips], r.measure))
