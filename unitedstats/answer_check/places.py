"""Whether a series is for the place that the answer or the question names."""

import re
import unicodedata
from collections.abc import Iterable
from typing import Literal

from unitedstats.answer_check.schemas import ReadSeries
from unitedstats.census.constants import STATE_FIPS
from unitedstats.census.questions import counties, partners, states
from unitedstats.irs.constants import POSTAL

NATION = "United States"
# A place the ID gives only by a code: "an area of Texas (code 26420)".
UNNAMED = "an area of "

# Newspaper abbreviations. Points and capitals are removed before looking here.
ABBREVIATIONS = {
    "ala": "Alabama", "ariz": "Arizona", "ark": "Arkansas", "calif": "California",
    "cal": "California", "colo": "Colorado", "conn": "Connecticut",
    "del": "Delaware", "fla": "Florida", "ill": "Illinois", "ind": "Indiana",
    "kan": "Kansas", "kans": "Kansas", "mass": "Massachusetts", "mich": "Michigan",
    "minn": "Minnesota", "miss": "Mississippi", "mont": "Montana",
    "neb": "Nebraska", "nebr": "Nebraska", "nev": "Nevada", "okla": "Oklahoma",
    "ore": "Oregon", "penn": "Pennsylvania", "penna": "Pennsylvania",
    "tenn": "Tennessee", "tex": "Texas", "wash": "Washington", "wis": "Wisconsin",
    "wisc": "Wisconsin", "wyo": "Wyoming", "pr": "Puerto Rico",
    "washington dc": "District of Columbia",
    "washington district of columbia": "District of Columbia",
    "nyc": "New York City",
}  # fmt: skip
SHORT = {code.lower(): name.lower() for name, code in POSTAL.items()} | {
    short: name.lower() for short, name in ABBREVIATIONS.items()
}
STATE_NAMES = {name.lower() for name in STATE_FIPS}
# One name for the countries that agencies and people write in two ways.
COUNTRIES = {
    "uk": "united kingdom", "great britain": "united kingdom",
    "uae": "united arab emirates", "eu": "european union", "myanmar": "burma",
    "czechia": "czech republic", "turkiye": "turkey", "macao": "macau",
    "cote divoire": "ivory coast", "total": "world", "all countries": "world",
}  # fmt: skip

DC = re.compile(r"\bWashington,? D\.? ?C\b\.?", re.IGNORECASE)
# The bank in New York sets rates for the nation.
FED = re.compile(
    r"\b(New York|Kansas City) Fed(eral Reserve( Bank)?)?\b"
    r"|\bFederal Reserve Bank of (New York|Kansas City)\b",
    re.IGNORECASE,
)
NEW_YORK_CITY = re.compile(r"\bNew York City\b|\bNYC\b", re.IGNORECASE)
IS_NATION = re.compile(
    r"((united states( of america)?|usa?|america|national(ly)?|nationwide|nation"
    r"|country|total|city average)\s*)+"
)
# "us" in small letters is a pronoun.
NAMES_NATION = re.compile(
    r"\bUSA?\b|\bU\.S\.|(?i:\bUnited States\b|\bnational(ly)?\b|\bnationwide\b"
    r"|\bthe (country|nation)\b)"
)
# The answer to "which state" is a place that the question does not name.
ASKS_WHERE = re.compile(
    r"\b(where|states?|count(y|ies)|metros?|cit(y|ies)|regions?)\b", re.IGNORECASE
)
FILLER = re.compile(r"\b(the|state of|state|statewide|entire|whole|region)\b")
COUNTY = re.compile(r" (county|parish)$")


def _plain(text: str) -> str:
    """Small letters without accents, points or apostrophes."""
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    return " ".join(re.sub(r"[.'\N{RIGHT SINGLE QUOTATION MARK}]", "", text).split())


def _parts(place: str) -> list[str]:
    """'Harris County, TX' -> ['harris county', 'texas']. The nation is NATION."""
    place = DC.sub("District of Columbia", place)
    # "Harris County TX" has no comma.
    place = re.sub(r"(?<=\w) ([A-Z]{2})$", r", \1", place.strip())
    found = []
    for part in re.split(r"[,;()]", _plain(place)):
        name = " ".join(FILLER.sub(" ", part).split())
        name = SHORT.get(name, name)
        if name:
            found.append(NATION if IS_NATION.fullmatch(name) else name)
    return found


def _country(name: str) -> frozenset[str]:
    """Its words, so that 'Korea, South' and 'South Korea' are one."""
    plain = " ".join(re.sub(r"[^\w ]", " ", FILLER.sub(" ", _plain(name))).split())
    return frozenset(COUNTRIES.get(plain, plain).split())


Fit = Literal["same", "part", "unknown", "other"]


def said_fits(said: str, series: ReadSeries) -> Fit:
    """Whether the place an answer gives is the series' own.

    'part': a city or county named like the larger area. 'unknown': the ID gives the
    area only by a code. A name this server does not recognise is 'other'.
    """
    given = _parts(said)
    if series.partners:
        # A figure on trade with Ecuador is for the United States and for Ecuador.
        abroad = " ".join(p for p in given if p != NATION)
        known = {_country(name) for name in series.partners}
        return "same" if not abroad or _country(abroad) in known else "other"
    assert series.place is not None
    if len(given) > 1:
        given = [p for p in given if p != NATION]
    if series.place.startswith(UNNAMED):
        inside = states(series.place)
        named = states(given[-1]) if given and given[-1] in STATE_NAMES else []
        local = len(given) > 1 or not (named or given == [NATION])
        return "unknown" if local and (not named or named == inside) else "other"
    own = _parts(series.place)
    if given == own:
        return "same"
    if len(given) == 1 and (given[0] in STATE_NAMES or given[0] == NATION):
        return "other"
    if len(own) < 2 or not given or (len(given) > 1 and given[1:] != own[1:]):
        return "other"
    if given[0] == own[0]:
        return "same"
    if COUNTY.sub("", given[0]) == own[0]:
        return "same"
    names = {COUNTY.sub("", own[0]), *own[0].split("-")}
    return "part" if given[0] in names else "other"


def _asked_place(series: ReadSeries, question: str) -> str | None:
    """The place the question names, if the series is for another one."""
    text = FED.sub(" ", DC.sub("District of Columbia", question))
    if series.partners:
        asked = partners(text)
        known = [_country(name) for name in series.partners]
        if asked != ["World"] and not any(
            _country(a) <= k for a in asked for k in known
        ):
            return ", ".join(asked)
    if series.place is None:
        return None
    local = counties(text)
    for name in local:
        text = text.replace(name, " ").replace(name.replace(",", ""), " ")
    if NEW_YORK_CITY.search(text):
        local.append("New York City")
        text = NEW_YORK_CITY.sub(" ", text)
    named = states(text)
    if series.place == NATION:
        return ", ".join(local + named) or None

    own = _parts(series.place)
    if own[0] in STATE_NAMES or series.place.startswith(UNNAMED):
        matches = bool(set(states(series.place)) & set(named))
    else:
        # Only the name of the county or region itself will do, not its state's.
        head = COUNTY.sub("", own[0])
        matches = re.search(rf"\b{re.escape(head)}\b", _plain(question)) is not None
    if matches:
        return None
    where = ASKS_WHERE.search(re.sub(r"(?i)united states", " ", text))
    if local or named:
        inside = set(states(series.place)) & set(named)
        return None if where and inside else ", ".join(local + named)
    return NATION if NAMES_NATION.search(text) and not where else None


def question_misfit(
    series: ReadSeries, question: str, others: Iterable[ReadSeries]
) -> str | None:
    """The place the question needs, unless another cited figure is for it.

    A national figure may stand next to a state's, or the world's next to a
    country's, to compare. One state's does not stand in for another's.
    """
    wrong = _asked_place(series, question)
    if wrong is None:
        return None
    world = {_country(name) for name in series.partners} & {_country("World")}
    broad = series.place == NATION and (not series.partners or bool(world))
    if (broad or wrong == NATION) and any(
        other.place and _asked_place(other, question) is None for other in others
    ):
        return None
    return wrong
