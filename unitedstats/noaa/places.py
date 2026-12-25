"""Names and codes of the nation, states, climate regions and counties."""

import csv
import io
import re
from typing import NamedTuple

from unitedstats.census.constants import STATE_FIPS
from unitedstats.core.errors import InvalidInput, NotFound, UpstreamError
from unitedstats.noaa import constants
from unitedstats.noaa.constants import DC_CODE, DC_FIPS, NATION, REGIONS, STATES

NATION_NAMES = {
    "us", "usa", "u.s.", "united states", "contiguous united states",
    "contiguous us", "contiguous u.s.", "conus", "lower 48",
}  # fmt: skip
DC_NAMES = {
    "dc", "d.c.", "district of columbia", "washington dc", "washington, dc",
    "washington d.c.", "washington, d.c.",
}  # fmt: skip
KINDS = re.compile(
    r" (county|parish|borough|census area|municipality|city and borough|city)$"
)


class Place(NamedTuple):
    # NOAA's code: three digits, or five for a county.
    code: str
    place_id: str
    name: str

    @property
    def base(self) -> tuple[int, int]:
        """The years NOAA compares this place with."""
        state = self.code if len(self.code) == 3 else f"0{self.code[:2]}"
        if state == constants.ALASKA:
            return constants.ALASKA_BASE
        return constants.HAWAII_BASE if state == constants.HAWAII else constants.BASE


STATE_PLACES = [
    Place(f"{number:03}", letters, name)
    for number, (letters, name) in enumerate(STATES.items(), start=1)
]
AREAS = [
    Place(NATION, "US", "United States (contiguous 48 states)"),
    *STATE_PLACES,
    *(Place(code, name, name) for code, name in REGIONS.items()),
]
# FIPS digits of a state -> NOAA's.
NOAA_STATE = {STATE_FIPS[p.name]: p.code[1:] for p in STATE_PLACES}


def area(text: str) -> Place | None:
    """The nation, a state or a region. None if it is none of them."""
    key = " ".join(text.split()).casefold()
    if key in NATION_NAMES:
        return AREAS[0]
    return next(
        (p for p in AREAS if key in (p.place_id.casefold(), p.name.casefold())), None
    )


def state(text: str) -> Place:
    found = area(text)
    if found not in STATE_PLACES:
        raise InvalidInput(f"{text!r} is not a state. Write Texas or TX.")
    return found


def county_code(fips: str) -> str:
    if fips == DC_FIPS:
        return DC_CODE
    if fips[:2] not in NOAA_STATE:
        raise NotFound(f"NOAA has no county {fips}.")
    return NOAA_STATE[fips[:2]] + fips[2:]


def is_fips(text: str) -> bool:
    return re.fullmatch(r"[0-9]{5}", text.strip()) is not None


def parse_counties(content: bytes) -> list[Place]:
    """The counties in Census's list of codes, without those of the territories."""
    letters = {p.place_id: p.name for p in STATE_PLACES}
    places = []
    try:
        for row in csv.DictReader(
            io.StringIO(content.decode("utf-8-sig")), delimiter="|"
        ):
            fips = row["STATEFP"] + row["COUNTYFP"]
            if fips == DC_FIPS:
                places.append(Place(DC_CODE, fips, row["COUNTYNAME"]))
            elif row["STATE"] in letters:
                name = f"{row['COUNTYNAME']}, {letters[row['STATE']]}"
                places.append(Place(county_code(fips), fips, name))
    except (KeyError, TypeError, UnicodeDecodeError) as exc:
        raise UpstreamError(
            "Census's list of counties has an unexpected layout."
        ) from exc
    if not places:
        raise UpstreamError("Census's list of counties is empty.")
    return places


def find_county(text: str, counties: list[Place]) -> Place:
    key = " ".join(text.split()).casefold()
    if key in DC_NAMES:
        key = DC_FIPS
    county, _, ending = (part.strip() for part in key.partition(","))
    if ending:
        in_state = area(ending)
        key = f"{county}, {in_state.name.casefold()}" if in_state else key
    for place in counties:
        if key in (place.place_id, place.name.casefold()):
            return place
    # "Harris, TX" is enough unless a city and a county share the name.
    state_name = key.partition(", ")[2]
    here = [p for p in counties if p.name.casefold().endswith(f", {state_name}")]
    short = [
        p for p in here if KINDS.sub("", p.name.casefold().split(",")[0]) == county
    ]
    if len(short) == 1:
        return short[0]
    near = short or [p for p in here or counties if county in p.name.casefold()]
    raise NotFound(
        f"NOAA has no place {text!r}. "
        + (
            f"Did you mean {'; '.join(p.name for p in near[:8])}?"
            if near
            else "It covers the US, states, its nine climate regions and counties, not "
            "cities. Write a county as 'Harris County, Texas'."
        )
    )
