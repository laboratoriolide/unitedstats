"""Read places, origins and years out of a question, to fill in a plan.

Every tool that reads a question uses these functions, so that a city or "Georgia"
means the same place in all of them.
"""

import re
from calendar import month_abbr, monthrange
from datetime import date
from typing import Literal, NamedTuple

from unitedstats.census.constants import STATE_FIPS
from unitedstats.irs.constants import STATES as POSTAL_NAMES

# Trading partners by their everyday name, longest first so that "South Korea" and
# "Guinea-Bissau" win over the shorter names inside them.
PARTNERS = tuple(
    sorted(
        """Afghanistan|Albania|Algeria|Angola|Argentina|Armenia|Aruba|Australia|Austria|
        Azerbaijan|Bahamas|Bahrain|Bangladesh|Barbados|Belarus|Belgium|Belize|Benin|
        Bermuda|Bolivia|Bosnia and Herzegovina|Botswana|Brazil|Brunei|Bulgaria|
        Burkina Faso|Burma|Cambodia|Cameroon|Canada|Cayman Islands|Chad|Chile|China|
        Colombia|Costa Rica|Croatia|Cuba|Cyprus|Czech Republic|
        Democratic Republic of Congo|Denmark|Dominican Republic|Ecuador|Egypt|
        El Salvador|Eritrea|Estonia|Ethiopia|European Union|Fiji|Finland|France|Gabon|
        Georgia|Germany|Ghana|Greece|Greenland|Guatemala|Guinea-Bissau|Guyana|Haiti|
        Honduras|Hong Kong|Hungary|Iceland|India|Indonesia|Iran|Iraq|Ireland|Israel|
        Italy|Ivory Coast|Jamaica|Japan|Jordan|Kazakhstan|Kenya|Kosovo|Kuwait|
        Kyrgyzstan|Laos|Latvia|Lebanon|Lesotho|Liberia|Libya|Lithuania|Luxembourg|
        Macau|Madagascar|Malawi|Malaysia|Mali|Malta|Mauritania|Mauritius|Mexico|
        Moldova|Mongolia|Montenegro|Morocco|Mozambique|Myanmar|Namibia|Nepal|
        Netherlands|New Zealand|Nicaragua|Nigeria|North Korea|Norway|Oman|Pakistan|
        Panama|Papua New Guinea|Paraguay|Peru|Philippines|Poland|Portugal|Qatar|
        Romania|Russia|Rwanda|Saudi Arabia|Senegal|Serbia|Sierra Leone|Singapore|
        Slovakia|Slovenia|Somalia|South Africa|South Korea|South Sudan|Spain|
        Sri Lanka|Suriname|Sweden|Switzerland|Syria|Taiwan|Tajikistan|Tanzania|
        Thailand|Togo|Trinidad and Tobago|Tunisia|Turkey|Turkmenistan|Uganda|Ukraine|
        United Arab Emirates|United Kingdom|Uruguay|Uzbekistan|Venezuela|Vietnam|
        Zambia|Zimbabwe""".replace("\n        ", "").split("|"),
        key=len,
        reverse=True,
    )
)

# Lines of ACS table B03001, Hispanic or Latino Origin by Specific Origin.
ORIGINS = {
    "mexican": "B03001_004", "puerto rican": "B03001_005", "cuban": "B03001_006",
    "dominican": "B03001_007", "costa rican": "B03001_009",
    "guatemalan": "B03001_010", "honduran": "B03001_011", "nicaraguan": "B03001_012",
    "panamanian": "B03001_013", "salvadoran": "B03001_014",
    "argentinean": "B03001_017", "bolivian": "B03001_018", "chilean": "B03001_019",
    "colombian": "B03001_020", "ecuadorian": "B03001_021", "paraguayan": "B03001_022",
    "peruvian": "B03001_023", "uruguayan": "B03001_024", "venezuelan": "B03001_025",
}  # fmt: skip
HISPANIC = "B03001_003"


# Cities a question names without their state, with the ACS name of each. First those
# whose name holds a state's, then the largest. Each is matched as written here or in
# lowercase: "which Texas city" does not name Texas City.
NEW_YORK = ("New York city, New York",)
CITIES = {
    "New York City": NEW_YORK,
    "New York city": NEW_YORK,
    "NYC": NEW_YORK,
    "Kansas City": ("Kansas City city, Missouri", "Kansas City city, Kansas"),
    "Oklahoma City": ("Oklahoma City city, Oklahoma",),
    "Virginia Beach": ("Virginia Beach city, Virginia",),
    "Colorado Springs": ("Colorado Springs city, Colorado",),
    "Iowa City": ("Iowa City city, Iowa",),
    "Missouri City": ("Missouri City city, Texas",),
    "Texas City": ("Texas City city, Texas",),
    "Michigan City": ("Michigan City city, Indiana",),
    "Oregon City": ("Oregon City city, Oregon",),
    "California City": ("California City city, California",),
    "Arkansas City": ("Arkansas City city, Kansas",),
    "Nevada City": ("Nevada City city, California",),
    "Los Angeles": ("Los Angeles city, California",),
    "Chicago": ("Chicago city, Illinois",),
    "Houston": ("Houston city, Texas",),
    "Phoenix": ("Phoenix city, Arizona",),
    "Philadelphia": ("Philadelphia city, Pennsylvania",),
    "San Antonio": ("San Antonio city, Texas",),
    "San Diego": ("San Diego city, California",),
    "Dallas": ("Dallas city, Texas",),
    "Austin": ("Austin city, Texas",),
    "San Jose": ("San Jose city, California",),
    "San Francisco": ("San Francisco city, California",),
    "Seattle": ("Seattle city, Washington",),
    "Denver": ("Denver city, Colorado",),
    "Boston": ("Boston city, Massachusetts",),
    "Detroit": ("Detroit city, Michigan",),
    "Las Vegas": ("Las Vegas city, Nevada",),
    "Baltimore": ("Baltimore city, Maryland",),
    "Atlanta": ("Atlanta city, Georgia",),
    "Miami": ("Miami city, Florida",),
    "New Orleans": ("New Orleans city, Louisiana",),
}
# "Dallas County" and "Miami-Dade" are counties, and "the Chicago Fed" is a bank.
CITY = re.compile(
    r"\b(?:"
    + "|".join(re.escape(form) for name in CITIES for form in (name, name.lower()))
    + r")\b(?!-|\s+(?:County|county|Parish|Fed)\b)"
)

CODES = {code: name for code, name in POSTAL_NAMES.items() if code != "DC"} | {
    "PR": "Puerto Rico"
}
# Codes that are also a word, a degree, an agency or a unit. They count as a state only
# after a city, after "in" or next to another state.
AMBIGUOUS_CODES = "AL AR CO CT DE HI ID IN LA MA MD ME MO MS MT NE OK OR PA PR SD VA"
AMBIGUOUS = frozenset(AMBIGUOUS_CODES.split())
_ANY_CODE = "|".join(CODES)
_CLEAR_CODE = "|".join(code for code in CODES if code not in AMBIGUOUS)
_STATE = "|".join(sorted(STATE_FIPS, key=len, reverse=True))
# Capitalized words that come before a state without being a city.
NOT_A_CITY_WORDS = """
    Among And Any Are Between Both Compare Did Do Does Each Every For From Has Have How
    However In Is Of Overall The Today U.S. US Was Were What Where Which Why United States
    January February March April May June July August September October November
    December"""
NOT_A_CITY = frozenset(NOT_A_CITY_WORDS.split())
CITY_AND_STATE = re.compile(
    rf"\b(?<!District of )([A-Z][\w.'-]*[a-z.](?: [A-Z][\w.'-]*[a-z.]){{0,3}}), ?({_STATE})\b"
)
COUNTY = re.compile(
    rf"\b((?:[A-Z][\w.'-]+ ){{1,3}})([Cc]ounty|[Pp]arish)\b(?:,? (?:in )?({_STATE})\b)?"
)

# "Harris and Dallas counties, Texas", or "Harris County and Dallas County, Texas". A
# state after "Harris County, " is no other county.
_WORDS = r"[A-Z][\w.'-]+(?: [A-Z][\w.'-]+){0,3}"
_AND = rf"(?:, and |, (?!(?<=County, |Parish, )(?:{_STATE})\b)| and | or )"
COUNTY_LIST = re.compile(
    rf"\b((?:{_WORDS}{_AND}){{1,9}}{_WORDS})"
    rf"( [Cc]ounties| [Pp]arishes|(?<= County)|(?<= Parish))"
    rf"(?:,? (?:in )?({_STATE})\b)?"
)

# Between "from" and "Georgia" there may be other countries, but no other direction.
_LIST = r"(?:(?!to\b|from\b|in\b)\w+,? ){0,4}"
COUNTRY_OF_GEORGIA = re.compile(
    r"\b(?:country|republic|nation) of georgia\b"
    r"|\bgeorgia,? \(?(?:the|a) country\b"
    rf"|\bexport\w*\b.*?\bto {_LIST}georgia\b"
    rf"|\bimport\w*\b.*?\bfrom {_LIST}georgia\b"
    rf"|\btrad(?:e|ing)\b.*?\bwith {_LIST}georgia\b"
    r"|\bforeign (?:aid|assistance)\b"
)
IMMIGRANTS = re.compile(
    r"\b(?:green cards?|permanent residen|naturaliz|citizen|immigra|migrant|encounter"
    r"|border patrol|apprehen|refugee|asyl)"
)
FROM_GEORGIA = re.compile(rf"\b(?:from|born in) {_LIST}georgia\b")


class City(NamedTuple):
    name: str
    # As the ACS writes it. "Kansas City" alone is two cities.
    acs_names: tuple[str, ...]


def spell_out(question: str) -> str:
    """The question with "Washington, DC" and state codes written as full names."""
    text = re.sub(
        r"\b(?:new york|ny) fed\b|\bfed(?:eral reserve bank)? of new york\b",
        "the Fed",
        question,
        flags=re.IGNORECASE,
    )
    dc = "District of Columbia"
    text = re.sub(
        rf"\bwashington,? ?(?:d\.? ?c\b\.?|{dc})", dc, text, flags=re.IGNORECASE
    )
    text = re.sub(r"\bD\.? ?C\b\.?", dc, text)

    def name(match: re.Match[str]) -> str:
        return match[1] + CODES[match[2]]

    text = re.sub(rf"(\b)({_CLEAR_CODE})\b(?!-)", name, text)
    before = r"(?:[A-Z][\w.'-]*[a-z.]|counties|parishes)"
    text = re.sub(rf"(\b{before}, ?)({_ANY_CODE})\b", name, text)
    # In a text all in capitals, "IN ME" says nothing.
    if not question.isupper():
        text = re.sub(rf"(\b[Ii]n )(?!LA\b)({_ANY_CODE})\b", name, text)
    joined = "(?:and|or|to|vs\\.?|versus|than)"
    text = re.sub(rf"(\b(?:{_STATE}) {joined} )({_ANY_CODE})\b", name, text)
    text = re.sub(rf"(\b)({_ANY_CODE})\b(?= {joined} (?:{_STATE})\b)", name, text)
    # On its own, "LA" is far more often the city than Louisiana.
    text = re.sub(r"\bLA\b", "Los Angeles", text)
    return COUNTY_LIST.sub(_each_county, text)


def _each_county(match: re.Match[str]) -> str:
    """The list with "Harris County, Texas" in full for each of its counties."""
    names, plural, state = match.groups()
    kind = {"c": " County", "p": " Parish"}.get(plural.strip()[:1].lower(), "")
    parts = re.split(r"(, and |, | and | or )", names)
    # "Compare Texas and Ohio counties" names two states.
    if kind and all(_place_name(name) in STATE_FIPS for name in parts[::2]):
        return match[0]
    for i in range(0, len(parts), 2):
        if _place_name(parts[i]) and not parts[i].endswith((" County", " Parish")):
            parts[i] += kind
        if state and parts[i].endswith((" County", " Parish")):
            parts[i] += f", {state}"
    return "".join(parts)


def _cities_with_state(text: str) -> list[re.Match[str]]:
    return [
        match
        for match in CITY_AND_STATE.finditer(text)
        if _is_city(_place_name(match[1]), match[2])
        and not match[1].endswith((" County", " Parish", " county", " parish"))
    ]


def _place_name(words: str) -> str:
    """Without the "In" or "Does" that a sentence may start with."""
    kept = words.split()
    while kept and kept[0] in NOT_A_CITY:
        kept.pop(0)
    return " ".join(kept)


def _is_city(name: str, state: str) -> bool:
    """ "Ohio, Texas" is a list, but "New York, New York" is the city."""
    return bool(name) and (name not in STATE_FIPS or name == state == "New York")


def cities(question: str) -> list[City]:
    text = spell_out(question)
    found = []
    for match in _cities_with_state(text):
        name, state = _place_name(match[1]), match[2]
        known = [n for n in CITIES.get(name, ()) if n.endswith(f", {state}")]
        found.append(
            City(f"{name}, {state}", tuple(known) or (f"{name} city, {state}",))
        )
        text = text.replace(match[0], " ")
    # Reversed, so that the first spelling of a name is the one kept.
    names = {name.lower(): name for name in reversed(CITIES)}
    for match in CITY.finditer(text):
        name = names[match[0].lower()]
        found.append(City(name, CITIES[name]))
    return list({city.acs_names: city for city in found}.values())


def _find(names: tuple[str, ...], text: str) -> list[str]:
    found = []
    for name in names:
        pattern = rf"\b{re.escape(name.lower())}s?\b"
        if re.search(pattern, text):
            found.append(name)
            text = re.sub(pattern, " ", text)
    return found


def _georgia_is_a_country(text: str) -> bool:
    text = text.lower()
    return bool(
        COUNTRY_OF_GEORGIA.search(text)
        or (IMMIGRANTS.search(text) and FROM_GEORGIA.search(text))
    )


def countries(question: str) -> list[str]:
    """Countries a question names. "Georgia" is the state unless the text says not."""
    text = spell_out(question)
    for match in _cities_with_state(text):
        text = text.replace(match[0], " ")
    found = _find(PARTNERS, re.sub(r"\bnew mexico\b", " ", text.lower()))
    if "Georgia" in found and not _georgia_is_a_country(text):
        found.remove("Georgia")
    return found


def partners(question: str) -> list[str]:
    return countries(question) or ["World"]


def origins(question: str) -> list[str]:
    text = question.lower().replace("dominican republic", "")
    lines = [ORIGINS[name] for name in _find(tuple(ORIGINS), text)]
    if not lines and re.search(r"\b(hispanic|latin[oa])s?\b", text):
        lines = [HISPANIC]
    return lines


def _without_counties(text: str) -> str:
    """The text with only the state of each county, if it has one."""
    return COUNTY.sub(
        lambda match: match[3] or "" if _county_name(match) else match[0], text
    )


def only_states(question: str) -> str:
    """The question without the state names that belong to a city, county or country."""
    text = CITY.sub(" ", _without_counties(spell_out(question)))
    if _georgia_is_a_country(text):
        text = re.sub(r"\bgeorgia\b", " ", text, flags=re.IGNORECASE)
    return text


def states(question: str) -> list[str]:
    names = tuple(sorted(STATE_FIPS, key=len, reverse=True))
    return _find(names, only_states(question).lower())


def states_alone(question: str) -> list[str]:
    """States named for themselves, not to say where a city or a county is."""
    text = spell_out(question)
    text = COUNTY.sub(lambda match: " " if _county_name(match) else match[0], text)
    for match in _cities_with_state(text):
        text = text.replace(match[0], " ")
    return states(text)


def _county_name(match: re.Match[str]) -> str:
    """Empty for "which Texas county", which names none."""
    name = _place_name(match[1])
    if not name or (match[2].islower() and name in STATE_FIPS):
        return ""
    return f"{name} {match[2].title()}"


def counties(question: str) -> list[str]:
    """Counties with their state, as in "Harris County, Texas".

    One without a state takes the only state the question names. If there is none, or
    several, it stays without.
    """
    named = states(question)
    only = named[0] if len(named) == 1 else None
    found = []
    for match in COUNTY.finditer(spell_out(question)):
        name, state = _county_name(match), match[3] or only
        if name:
            found.append(f"{name}, {state}" if state else name)
    return list(dict.fromkeys(found))


class Period(NamedTuple):
    """The years a question asks about. None is an end left open."""

    first: int | None
    last: int | None
    # Each year, when the question lists them instead of giving a range.
    listed: tuple[int, ...] = ()


_YEAR = r"(?:fy ?)?((?:19|20)\d\d)(?:\b|(?=q[1-4]\b))"
_MONTH = (
    r"\b(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?"
    r"|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b\.?"
)
_ORDINALS = ("first", "second", "third", "fourth")
_PART = rf"(?:{'|'.join(_ORDINALS)}|1st|2nd|3rd|4th)"
_DAY = r"\d{1,2}(?:st|nd|rd|th)?"
_WITHIN_YEAR = rf"{_MONTH}|\bquarter\b|\bhalf\b|\bq[1-4]\b"
# What may stand between "since" and the year.
_FILL = (
    r"(?:(?:the|fiscal|calendar|tax|years?|start|end|beginning|of|early|late|mid"
    rf"|{_WITHIN_YEAR}|{_PART}|{_DAY},?)[ -])*"
)
CLOSED = re.compile(
    rf"\bbetween {_FILL}{_YEAR} and {_FILL}{_YEAR}"
    rf"|\b{_YEAR} ?(?:to|through|thru|until|till|up to|[-\u2013\u2014]) ?{_FILL}{_YEAR}"
)
SINCE = re.compile(
    rf"\b(since|after|from|starting(?: in)?|beginning(?: in)?) {_FILL}{_YEAR}"
    rf"|\b{_YEAR} (?:onwards?|to (?:now|today|date|(?:the )?present))\b"
)
BEFORE = re.compile(rf"\b(before|prior to|until|till|through|up to) {_FILL}{_YEAR}")


def period(question: str) -> Period | None:
    text = question.lower()
    # "in the 1980s" is ten years; "since the 1980s" starts with the first of them.
    text = re.sub(
        r"\b(?:in|during|over|of) the ((?:19|20)\d)0s\b",
        r"between \g<1>0 and \g<1>9",
        text,
    )
    text = re.sub(r"\b((?:19|20)\d0)s\b", r"\1", text)
    years = sorted({int(year) for year in re.findall(rf"\b{_YEAR}", text)})
    if not years:
        return None
    if CLOSED.search(text):
        return Period(years[0], years[-1])
    since, before = SINCE.search(text), BEFORE.search(text)
    if not since and not before:
        return Period(years[0], years[-1], tuple(years))
    # A year named besides the range, as in "since 2010, compared with 2005", widens it.
    first = last = None
    if since:
        start = int(since[2] or since[3])
        others = [year for year in years if year != start]
        # "After March 2020" still holds the rest of 2020.
        whole = since[1] == "after" and not re.search(_WITHIN_YEAR, since[0])
        first = min([start + whole, *others])
    if before:
        end = int(before[2])
        others = [year for year in years if year != end]
        whole = before[1] in ("before", "prior to") and not re.search(
            _WITHIN_YEAR, before[0]
        )
        last = max([end - whole, *others])
    return Period(first, last)


# Dates within a year. A quarter of a fiscal year is not one: only its year is read.
_IN = r"(?:,| of)? (?:the )?(?P<year>(?:19|20)\d\d)\b"
_ORDINAL = r"(?:st|nd|rd|th)?"
# In this order: each match is removed, so "16 December 2026" is not read as a month.
_DATES = tuple(
    re.compile(pattern)
    for pattern in (
        rf"(?P<month>{_MONTH}) (?P<day>\d{{1,2}}){_ORDINAL}{_IN}",
        rf"\b(?P<day>\d{{1,2}}){_ORDINAL}(?: of)? (?P<month>{_MONTH}){_IN}",
        r"\b(?P<year>(?:19|20)\d\d)-(?P<month>0[1-9]|1[0-2])(?:-(?P<day>\d\d))?\b",
        (
            rf"(?P<month>{_MONTH})"
            rf"(?: ?(?:to|through|until|and|or|-|\u2013) ?(?P<last_month>{_MONTH}))?{_IN}"
        ),
        rf"\b(?P<part>{_PART}) (?P<size>quarter|half){_IN}",
        rf"\bq(?P<part>[1-4]){_IN}",
        r"\b(?P<year>(?:19|20)\d\d)[- ]?q(?P<part>[1-4])\b",
    )
)
Unit = Literal["day", "month", "quarter", "year"]


class Dates(NamedTuple):
    """The first and last day a question asks about. None is an end left open."""

    first: date | None
    last: date | None
    # The smallest unit it names: "June 2026" is a month, and "2026" a year.
    unit: Unit


class _Dated(NamedTuple):
    first: date
    last: date
    unit: Unit


def _month(name: str) -> int:
    return int(name) if name.isdigit() else list(month_abbr).index(name[:3].title())


def _read_date(match: re.Match[str]) -> _Dated | None:
    parts = {k: v.lower() for k, v in match.groupdict().items() if v}
    year = int(parts["year"])
    unit: Unit = "month"
    if part := parts.get("part"):
        number = int(part[0]) if part[0].isdigit() else _ORDINALS.index(part) + 1
        size = 6 if parts.get("size") == "half" else 3
        first, last = (number - 1) * size + 1, number * size
        unit = "month" if size == 6 else "quarter"
    else:
        first = _month(parts["month"])
        last = _month(parts.get("last_month") or parts["month"])
    try:
        if parts.get("day"):
            only = date(year, first, int(parts["day"]))
            return _Dated(only, only, "day")
        end = date(year, last, monthrange(year, last)[1])
        return _Dated(date(year, first, 1), end, unit)
    except ValueError:
        # "February 30" is no date, and monthrange raises its own ValueError.
        return None


def dates(question: str) -> Dates | None:
    """The days of `period`, with the months, quarters and days the question names."""
    asked = period(question)
    if asked is None:
        return None
    text = question.lower()
    named = []
    for pattern in _DATES:
        named += [found for m in pattern.finditer(text) if (found := _read_date(m))]
        text = pattern.sub(" ", text)
    # "From June 2025 to 2026" starts in June and ends with the year.
    starts = [d.first for d in named if d.first.year == asked.first]
    ends = [d.last for d in named if d.last.year == asked.last]
    units: tuple[Unit, ...] = ("day", "month", "quarter")
    return Dates(
        min(starts, default=date(asked.first, 1, 1) if asked.first else None),
        max(ends, default=date(asked.last, 12, 31) if asked.last else None),
        next((unit for unit in units if unit in {d.unit for d in named}), "year"),
    )


PUBLISHED_IN = r"\b(?:published|released|reported|announced|came out) (?:in|on) "


def months(question: str) -> tuple[list[str], list[str]]:
    """The months a question asks about, and the ones it says a figure came out in.

    A date with its day is when something was published, and counts as neither. A year
    without a month stands for its twelve.
    """
    text = question.lower()

    def take(pattern: str) -> list[str]:
        nonlocal text
        found: list[str] = []
        for match in re.finditer(pattern, text):
            named = _read_date(match)
            if named and named.unit != "day":
                first = named.first.year * 12 + named.first.month - 1
                last = named.last.year * 12 + named.last.month - 1
                found += [f"{n // 12}-{n % 12 + 1:02d}" for n in range(first, last + 1)]
        text = re.sub(pattern, " ", text)
        return found

    published = [m for p in _DATES for m in take(PUBLISHED_IN + p.pattern)]
    asked = [m for p in _DATES for m in take(p.pattern)]
    if not asked and (years := period(text)) and years.first and years.last:
        listed = years.listed or range(years.first, years.last + 1)
        asked = [f"{y}-{n:02d}" for y in listed for n in range(1, 13)]
    return sorted(set(asked)), sorted(set(published))


def in_fiscal_years(question: str) -> str:
    """The question with "October 2025" written as 2026, the fiscal year it is in."""

    def year(match: re.Match[str]) -> str:
        found = _read_date(match)
        if found is None:
            return match[0]
        first, last = (d.year + (d.month >= 10) for d in (found.first, found.last))
        return f"{first}" if first == last else f"{first} to {last}"

    text = question
    for pattern in _DATES:
        text = re.sub(pattern.pattern, year, text, flags=re.IGNORECASE)
    return text


def without_us(question: str) -> str:
    """The United States and the State Department are not states to compare."""
    us = r"\b(?:united states|state department|department of state)\b"
    return re.sub(us, " ", question.lower())


LEVELS = {"state": "states", "county": "counties", "country": "countries"}


def names_level(question: str, level: str) -> bool:
    """Whether it speaks of states, counties or countries in general."""
    return bool(re.search(rf"\b(?:{level}|{LEVELS[level]})\b", without_us(question)))


def survey_places(question: str) -> list[str]:
    """What to ask the ACS for: a whole group, or each place. Empty for the nation.

    Every county of the nation is more than one call can give.
    """
    towns = [name for city in cities(question) for name in city.acs_names]
    alone = states_alone(question)
    named = towns + counties(question) + alone
    if asks_which(question, "state") or not named and asks_each_state(question):
        return ["all states"]
    if named == alone and names_level(question, "county"):
        return [f"all counties in {state}" for state in alone]
    return named


def asks_each_state(question: str) -> bool:
    """Whether it asks about the states in general, as in "poverty by state"."""
    each = r"\b(?:each|every|by|per) state\b|\b(?:all|the|across|between) (?:\w+ )?states\b"
    return bool(re.search(each, without_us(question)))


def asks_which(question: str, level: str) -> bool:
    """Whether it asks which state, or which county, leads."""
    text = without_us(question)
    several = rf"\b(?:which|what|top|most|list|rank\w*)\b.*\b{LEVELS[level]}\b"
    one = rf"\b(?:which|what) (?:us |u\.s\. |american )?{level}\b"
    # "Is Mississippi the poorest state?" needs the others too.
    is_first = rf"\bthe (?:(?:\w+est|most|least) (?:\w+ )?){level}\b"
    with_the = rf"\b{level} (?:with|that has|has) the (?:\w+est|most|least)\b"
    return any(re.search(p, text) for p in (several, one, is_first, with_the))


def ranking(question: str) -> dict[str, str | bool] | None:
    """What to order places by, if the question asks which state or county leads."""
    text = question.lower()
    if not (
        asks_which(question, "state")
        or asks_which(question, "county")
        or re.search(r"\bwhich\b.*\bcounty\b", text)
    ):
        return None
    lowest = bool(
        re.search(r"\b(los\w+|lost|declin\w+|shr[aiu]nk\w*|smallest|fewest)\b", text)
    )
    if re.search(r"\b(fast\w*|percent|rate)\b", text):
        by = "percent_change"
    elif (
        lowest
        and not re.search(r"\b(smallest|fewest)\b", text)
        or re.search(r"\b(gr[eo]w\w*|gain\w*|add\w*)\b", text)
    ):
        by = "change"
    else:
        by = "population"
    return {"rank_by": by} | ({"lowest": True} if lowest else {})
