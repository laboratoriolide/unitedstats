"""Addresses, terms and names of the U.S. Drought Monitor.

Read on droughtmonitor.unl.edu on 2026-12-25. The data service needs no key. The map's
authors work at a university and three federal agencies, so it has terms of its own.
"""

from datetime import date
from typing import Literal

from unitedstats.census.constants import STATE_FIPS
from unitedstats.ers.constants import STATES as FIFTY_AND_DC

SITE = "https://droughtmonitor.unl.edu"
API = "https://usdmdataservices.unl.edu/api"
PERMISSION = f"{SITE}/About/Permission.aspx"

LICENCE = (
    "The authors authorize use of the map and its data by third parties, commercial or "
    f"not, if they are credited in the words of the notice ({PERMISSION})."
)
# The wording is theirs, with "Data" chosen from their "[Map / Data]".
NOTICE = (
    "The U.S. Drought Monitor is jointly produced by the National Drought Mitigation "
    "Center at the University of Nebraska-Lincoln, the U.S. Department of Agriculture, "
    "the National Oceanic and Atmospheric Administration and NASA. Data courtesy of "
    f"NDMC, via {SITE}."
)

# Every map is dated on a Tuesday, and there is one for each week since this one.
FIRST_MAP = date(2000, 1, 4)
# With no dates: the newest map and those of the four weeks before.
DEFAULT_DAYS = 28
# About 80 KB, under the limit of an answer.
MAX_ROWS = 500
MAX_PLACES = 60
MAX_RANKED = 100

Measure = Literal["area_percent", "people", "people_percent"]
Level = Literal["D0", "D1", "D2", "D3", "D4"]
Counting = Literal["or_worse", "only"]
# Measure -> the end of the name of the call, and the units.
MEASURES: dict[Measure, tuple[str, str]] = {
    "area_percent": ("AreaPercent", "Percent of the area"),
    "people": ("Population", "People"),
    "people_percent": ("PopulationPercent", "Percent of the people"),
}
LEVELS: dict[str, str] = {
    "D0": "Abnormally dry: going into or coming out of drought, not in drought",
    "D1": "Moderate drought",
    "D2": "Severe drought",
    "D3": "Extreme drought",
    "D4": "Exceptional drought",
}
# The service's own numbers for its two ways of counting.
FORMATS: dict[Counting, str] = {"or_worse": "1", "only": "2"}

STATES = FIFTY_AND_DC | {"Puerto Rico": "PR"}
FIPS = {letters: STATE_FIPS[name] for name, letters in STATES.items()}


def columns(counting: Counting) -> list[str]:
    """Names for the service's None, D0, D1, D2, D3 and D4, which mean two things."""
    ending = "_only" if counting == "only" else "_or_worse"
    return ["none", *(f"d{n}{ending}" for n in range(4)), "d4"]
