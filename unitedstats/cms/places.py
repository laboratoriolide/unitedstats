"""The places and periods that a caller asks for, checked before any request."""

import re
import unicodedata
from typing import Literal, NamedTuple

from unitedstats.cms.constants import ALL_STATES, FIFTY_AND_DC, NATION, TERRITORIES
from unitedstats.core.errors import InvalidInput

Frequency = Literal["month", "year"]
STATES = FIFTY_AND_DC | TERRITORIES
_GROUP = re.compile(r"all counties(?: in (.+))?")


class Selection(NamedTuple):
    nation: bool
    states: list[str]
    counties: list[tuple[str, str]]  # the county as written, and its state
    # States whose counties are all wanted. "" is every state.
    all_counties: list[str]


def plain(name: str) -> str:
    """A name to match by: "Doña Ana" and "Dona Ana", "LaSalle" and "La Salle"."""
    text = unicodedata.normalize("NFKD", name.lower())
    return re.sub(r"[^a-z0-9]", "", text)


def _state(text: str) -> str | None:
    known = {name.lower(): name for name in STATES}
    known |= {code.lower(): name for name, code in STATES.items()}
    known |= {
        "u.s. virgin islands": "Virgin Islands",
        "washington, dc": "District of Columbia",
    }
    return known.get(" ".join(text.lower().split()))


def read_places(places: list[str]) -> Selection:
    nation = False
    states: list[str] = []
    counties: list[tuple[str, str]] = []
    groups: list[str] = []
    for place in places:
        text = " ".join(place.split())
        key = text.lower()
        if key in ("us", "usa", "u.s.", NATION.lower()):
            nation = True
        elif key == ALL_STATES:
            states += STATES
        elif group := _GROUP.fullmatch(key):
            state = _state(group[1]) if group[1] else ""
            if state is None:
                raise InvalidInput(f"Cannot list {text!r}. Name one state after 'in'.")
            groups.append(state)
        elif state := _state(text):
            states.append(state)
        else:
            county, _, end = text.rpartition(",")
            state = _state(end)
            if not county or not state:
                raise InvalidInput(
                    f"{place!r} is not a place in these data. Give a state's name or "
                    f"postal code, a county as 'Harris County, Texas', {NATION!r}, "
                    f"{ALL_STATES!r}, 'all counties in Texas' or 'all counties'."
                )
            counties.append((county.strip(), state))
    if not (nation or states or counties or groups):
        raise InvalidInput("Give at least one place.")
    return Selection(
        nation,
        list(dict.fromkeys(states)),
        list(dict.fromkeys(counties)),
        [""] if "" in groups else list(dict.fromkeys(groups)),
    )


def check_period(text: str | None, frequency: Frequency, last: bool) -> str | None:
    """'2025' for a year; '2025-10' for a month, or '2025' for all of its months."""
    if text is None:
        return None
    text = text.strip()
    if re.fullmatch(r"[12]\d{3}", text):
        return text if frequency == "year" else f"{text}-{'12' if last else '01'}"
    if frequency == "month" and re.fullmatch(r"[12]\d{3}-(0[1-9]|1[0-2])", text):
        return text
    form = "'2025'" if frequency == "year" else "'2025-10'"
    raise InvalidInput(f"{text!r} is not a {frequency}. Write it as {form}.")


def check_dates(
    start: str | None, end: str | None, frequency: Frequency
) -> tuple[str | None, str | None]:
    first = check_period(start, frequency, last=False)
    last = check_period(end, frequency, last=True)
    if first and last and first > last:
        raise InvalidInput("start is after end.")
    return first, last


def choose(
    known: list[str],
    start: str | None,
    end: str | None,
    count: int,
) -> list[str]:
    """The periods to give, newest first: those asked for, or the newest `count`."""
    inside = sorted(
        (p for p in known if (start or "") <= p <= (end or "9999")), reverse=True
    )
    return inside if start else inside[:count]
