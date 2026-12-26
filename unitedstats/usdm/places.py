"""Names and codes of the nation, the states and the counties."""

import re
import unicodedata
from collections.abc import Iterable
from typing import Literal, NamedTuple

from unitedstats.core.errors import InvalidInput, NotFound
from unitedstats.usdm.constants import FIPS, STATES

Service = Literal["USStatistics", "StateStatistics", "CountyStatistics"]
KINDS = re.compile(
    r" (county|parish|borough|census area|municipality|city and borough|city"
    r"|municipio|planning region)$"
)


class Place(NamedTuple):
    service: Service
    # What the service takes in `aoi`, and how it writes the place in its rows.
    aoi: str
    key: str
    place_id: str
    name: str


# The service's "Total" is the 50 states, D.C. and Puerto Rico: their square miles add
# up to it (checked on the map of 2026-12-22).
NATION = Place(
    "USStatistics",
    "total",
    "Total",
    "US",
    "United States (50 states, D.C. and Puerto Rico)",
)
CONTIGUOUS = Place(
    "USStatistics", "conus", "CONUS", "CONUS", "Contiguous United States (lower 48)"
)
STATE_PLACES = [
    Place("StateStatistics", FIPS[letters], letters, letters, name)
    for name, letters in STATES.items()
]
OTHER_NAMES = {
    "usa": NATION, "u.s.": NATION, "united states": NATION, "nation": NATION,
    "lower 48": CONTIGUOUS, "contiguous united states": CONTIGUOUS,
    "contiguous us": CONTIGUOUS, "contiguous u.s.": CONTIGUOUS,
    "continental us": CONTIGUOUS, "continental united states": CONTIGUOUS,
}  # fmt: skip
DC = {"d.c.", "washington dc", "washington, dc", "washington d.c.", "washington, d.c."}


def plain(text: str) -> str:
    """Lower case without accents: the service writes "Dona Ana"."""
    marked = unicodedata.normalize("NFD", " ".join(text.split()).casefold())
    return "".join(c for c in marked if not unicodedata.combining(c))


def area(text: str) -> Place | None:
    """The nation or a state. None if it is neither."""
    key = plain(text)
    if key in DC:
        key = "dc"
    known = (NATION, CONTIGUOUS, *STATE_PLACES)
    return OTHER_NAMES.get(key) or next(
        (p for p in known if key in (plain(p.place_id), plain(p.name))), None
    )


def state(text: str) -> Place:
    found = area(text)
    if found is None or found.service != "StateStatistics":
        raise InvalidInput(
            f"{text!r} is not a state, D.C. or Puerto Rico. Write TX or Texas."
        )
    return found


def county(fips: str, name: str = "") -> Place:
    return Place("CountyStatistics", fips, fips, fips, name or f"County {fips}")


def is_fips(text: str) -> bool:
    return re.fullmatch(r"[0-9]{5}", text.strip()) is not None


def split_county(text: str) -> tuple[str, Place]:
    """'Harris County, Texas' -> its name and its state."""
    name, comma, ending = text.rpartition(",")
    if not comma or not name.strip():
        raise NotFound(
            f"The Drought Monitor's data have no place {text!r}. Give US, 'lower 48', a "
            "state, or a county with its state, as in 'Harris County, Texas'. There "
            "are no figures here for cities."
        )
    return plain(name), state(ending)


def pick_county(text: str, inside: Place, counties: Iterable[Place]) -> Place:
    """The county of that name among those of its state."""
    wanted = plain(text)
    names = [(plain(p.name.rpartition(",")[0]), p) for p in counties]
    exact = [p for name, p in names if name == wanted]
    # "Harris" is enough unless a city and a county share the name.
    short = [p for name, p in names if KINDS.sub("", name) == wanted]
    found = exact or short
    if len(found) == 1:
        return found[0]
    near = found or [p for name, p in names if wanted in name]
    hint = f" Did you mean {'; '.join(p.name for p in near[:8])}?" if near else ""
    raise NotFound(f"{inside.name} has no county {text!r} in the data.{hint}")
