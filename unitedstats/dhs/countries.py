"""Match a country's everyday name with the way DHS and CBP print it."""

import re
import unicodedata
from collections.abc import Iterable
from difflib import get_close_matches

from unitedstats.core.errors import InvalidInput, NotFound
from unitedstats.dhs import constants

# Everyday names that DHS prints another way, both without accents or apostrophes.
OTHER_NAMES = {
    "czech republic": "czechia",
    "democratic republic of congo": "congo, democratic republic",
    "democratic republic of the congo": "congo, democratic republic",
    "ivory coast": "cote divoire",
    "myanmar": "burma",
}


def _plain(name: str) -> str:
    text = unicodedata.normalize("NFKD", name.casefold())
    return re.sub(r"[^a-z0-9(), ]", "", text).strip()


def _aliases(printed: str) -> set[str]:
    """'Korea, South' is also 'South Korea'; 'MYANMAR (BURMA)' is also 'Burma'."""
    name = _plain(printed)
    found = {name}
    if inside := re.fullmatch(r"(.+?) \((.+)\)", name):
        found |= set(inside.groups())
    if ", " in name:
        first, rest = name.split(", ", 1)
        found |= {first, f"{rest} {first}"}
    return found


def check(countries: list[str] | None) -> list[str] | None:
    if countries is None:
        return None
    names = list(dict.fromkeys(c.strip() for c in countries if c.strip()))
    if not 1 <= len(names) <= constants.MAX_COUNTRIES:
        raise InvalidInput(f"Give 1 to {constants.MAX_COUNTRIES} countries.")
    return names


def find(wanted: str, printed: Iterable[str], hint: str = "") -> str:
    """The printed name. It never picks between two countries."""
    names = list(printed)
    key = _plain(wanted)
    exact = [n for n in names if _plain(n) == key]
    found = exact or [n for n in names if key in _aliases(n)]
    if not found and key in OTHER_NAMES:
        found = [n for n in names if _plain(n) == OTHER_NAMES[key]]
    if len(found) == 1:
        return found[0]
    if found:
        raise InvalidInput(f"{wanted!r} can be {' or '.join(found)}. Say which.")
    by_plain = {_plain(n): n for n in names}
    close = [by_plain[c] for c in get_close_matches(key, by_plain, n=5)]
    close += [n for p, n in by_plain.items() if key and key in p and n not in close]
    raise NotFound(
        f"No figures for {wanted!r}."
        + (f" Did you mean {', '.join(close[:8])}?" if close else "")
        + hint
    )
