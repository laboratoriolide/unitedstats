"""Finds a county or a metro area by the name a person would write.

A county has the word County, or what its state calls one: Parish, Borough. Any other
name is a metro area, found by one of its cities, as in "Anaheim, CA".
"""

import re
import unicodedata
from typing import NamedTuple

from unitedstats.core.errors import InvalidInput
from unitedstats.epa.constants import NATION_NAMES, STATES, Level

DC = "District of Columbia"
KINDS = re.compile(
    r" (?:county|parish|city and borough|borough|census area|municipality|municipio)$"
)
# Metro areas whose own name ends with County.
METRO_COUNTIES = {
    "athens clarke county",
    "augusta richmond county",
    "louisville jefferson county",
}
# Cities that belong to no county, outside Virginia.
CITY_COUNTIES = {"baltimore city", "st louis city"}
CENSUS_AREAS = {
    "Bethel", "Skagway-Hoonah-Angoon", "Valdez-Cordova", "Wrangell Petersburg",
    "Yukon-Koyukuk",
}  # fmt: skip
CODES = {code: name for name, code in STATES.items()}
NAMES = {name.lower(): name for name in STATES}


class Wanted(NamedTuple):
    level: Level
    # In plain letters: a county's name, one city of a metro area, or its CBSA code.
    key: str
    state: str | None
    text: str


def plain(text: str) -> str:
    """'Doña Ana' -> 'dona ana', 'Saint Louis' -> 'st louis', "George's" -> 'georges'."""
    text = unicodedata.normalize("NFKD", text.lower())
    text = "".join(c for c in text if not unicodedata.combining(c) and c not in "'’")
    text = " ".join(re.sub(r"[^a-z0-9]+", " ", text).split())
    return re.sub(r"\bsaint(e?)\b", r"st\1", text)


def find_state(text: str) -> str | None:
    text = " ".join(text.replace(".", "").split())
    # A metro area in several states: "NY-NJ-PA".
    return CODES.get(text.upper().split("-")[0]) or NAMES.get(text.lower())


def state_named(text: str) -> str:
    if found := find_state(text):
        return found
    raise InvalidInput(f"{text!r} is not a state. Write Texas or TX.")


def read_place(text: str) -> Wanted:
    text = " ".join(text.split())
    if re.fullmatch(r"[0-9]{5}", text):
        return Wanted("metro", text, None, text)
    whole = plain(text)
    if whole in ("dc", "d c", plain(DC)):
        return Wanted("county", plain(DC), DC, text)
    if whole in ("washington dc", "washington d c"):
        return Wanted("metro", "washington", DC, text)
    name, comma, ending = text.rpartition(",")
    if not comma:
        name, state = text, None
    else:
        state = state_named(ending)
    key = plain(name)
    if not key:
        raise InvalidInput("Give the name of a county or a metro area.")
    if key in NATION_NAMES or (not comma and key in NAMES and key != "new york"):
        raise InvalidInput(
            f"EPA gives no air quality index for {text}, only for counties and metro "
            "areas. For those of a state, use epa_rank_air_quality with `state`. For "
            "one place, write 'Harris County, Texas' or 'Houston, TX'."
        )
    is_city = key.endswith(" city") and (state == "Virginia" or key in CITY_COUNTIES)
    is_county = KINDS.search(key) and key not in METRO_COUNTIES
    if is_county or is_city or state == "Virgin Islands":
        return Wanted("county", KINDS.sub("", key), state, text)
    return Wanted("metro", key, state, text)


def county_label(county: str, state: str) -> str:
    """The county as people write it. EPA's files have 'Harris' and 'Baltimore (City)'."""
    if state == DC:
        return DC
    county = county.replace("(City)", "City")
    if county.endswith(" City") or state == "Virgin Islands":
        kind = ""
    elif state == "Alaska":
        kind = " Census Area" if county in CENSUS_AREAS else " Borough"
        kind = " Municipality" if county == "Anchorage" else kind
    else:
        kind = {"Louisiana": " Parish", "Puerto Rico": " Municipio"}.get(
            state, " County"
        )
    return f"{county}{kind}, {state}"


def matches(
    wanted: Wanted, level: Level, name: str, states: tuple[str, ...], code: str | None
) -> bool:
    """Whether a row of the file is the place, or a metro area that holds the city."""
    if level != wanted.level:
        return False
    if wanted.key.isdigit():
        return code == wanted.key
    if wanted.state and wanted.state not in states:
        return False
    if level == "county":
        return plain(name).replace(" ", "") == wanted.key.replace(" ", "")
    return f" {wanted.key} " in f" {plain(name)} "
