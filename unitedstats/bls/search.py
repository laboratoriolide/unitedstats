"""Turns everyday words into BLS series IDs, without calling BLS.

The API has no search. The headline series are matched by their words. For job turnover,
state unemployment, wages by occupation and jobs by county, the measure, the place, the industry and the
occupation are read from the text and the IDs are built from them.
"""

import re
from functools import cache
from typing import NamedTuple

from unitedstats.bls import county_search
from unitedstats.bls.catalogue import (
    PUERTO_RICO,
    REGIONS,
    STATES,
    describe,
    local_id,
    turnover_id,
    wages_id,
)
from unitedstats.bls.occupations import OCCUPATIONS
from unitedstats.bls.series import SERIES, Series
from unitedstats.census import questions

MAX_OCCUPATIONS = 6
# With more places than this, only the main measure of each is returned.
FEW_PLACES = 3

PLACES = {
    name.lower(): code for code, name in {**STATES, **PUERTO_RICO, **REGIONS}.items()
}
EVERY_STATE = re.compile(
    r"\b(?:all|by|each|every|which|what|across|among|per)\s+(?:us\s+|u\.s\.\s+)?"
    r"states?\b(?!\s+of\b)"
)

TURNOVER_WORDS = {
    "JO": r"openings?|vacanc(?:y|ies)|unfilled",
    "HI": r"hires?|hired|hiring",
    "TS": r"separations?|turnover",
    "QU": r"quits?|quitting|resign(?:ed|ing|ations?)?",
    "LD": r"layoffs?|laid off|discharges?|fired|firings?",
}
INDUSTRY_WORDS = {
    "110099": r"mining|logging",
    "230000": r"construction",
    "300000": r"manufacturing|factory|factories",
    "320000": r"durable goods",
    "340000": r"non-?durable goods",
    "420000": r"wholesale",
    "440000": r"retail",
    "480099": r"transportation|warehousing|utilities",
    "510000": r"information (?:sector|industry)",
    "520000": r"finance|insurance|banking",
    "530000": r"real estate",
    "540099": r"professional(?: and business)? services|business services",
    "610000": r"private education(?:al services)?",
    "620000": r"health ?care|social assistance|hospitals?",
    "700000": r"leisure(?: and hospitality)?|hospitality",
    "710000": r"arts|entertainment|recreation",
    "720000": r"accommodation|food services?|restaurants?|hotels?",
    "910000": r"federal(?: government)?",
    "920000": r"state and local(?: government)?",
    "900000": r"government|public sector",
    "100000": r"private sector|total private",
}
# In this order: each match is removed, so "unemployment" is not read as "employment".
LOCAL_WORDS = {
    "08": r"participation(?: rate)?",
    "07": r"employment[- ](?:to[- ])?population(?: ratio)?",
    "03": r"unemployment(?: rates?)?|jobless(?:ness)?(?: rates?)?",
    "04": r"unemployed",
    "06": r"labou?r force",
    "05": r"employment|employed",
}
WAGE_WORDS = re.compile(
    r"\b(?:wages?|pay|paid|pays|salary|salaries|earn|earns|earnings|income|make|makes|"
    r"compensation|percentiles?|oews)\b"
)
# Words that say nothing about which occupation is meant.
FILLER_WORDS = """
    a an and annual are as average by can compare compared current did do does
    employed employee employment figure find for from get gets give hour hourly how id in
    is it job kind latest level many mean median month monthly most much national newest
    number occupation occupational of on or people person rate salaried series state
    statistic than that the their there they to typical united us usa vs was were what
    when which who with work worker year yearly"""
FILLER = frozenset(FILLER_WORDS.split())
# Everyday names that are not in the official titles, or that fit too many of them.
ALIASES = {
    "all occupations": ("00-0000",),
    "all workers": ("00-0000",),
    "attorney": ("23-1011",),
    "babysitter": ("39-9011",),
    "ceo": ("11-1011",),
    "construction worker": ("47-2061",),
    "cop": ("33-3051",),
    "delivery driver": ("53-3033", "53-3031"),
    "doctor": ("29-1215", "29-1216", "29-1229"),
    "factory worker": ("51-0000",),
    "farm worker": ("45-2092", "45-2093"),
    "high school teacher": ("25-2031",),
    "nanny": ("39-9011",),
    "nurse": ("29-1141", "29-2061", "29-1171"),
    "physician": ("29-1215", "29-1216", "29-1229"),
    "police officer": ("33-3051",),
    "software engineer": ("15-1252",),
    "teacher": ("25-2021", "25-2022", "25-2031"),
    "truck driver": ("53-3032", "53-3033"),
    "warehouse worker": ("53-7062", "53-7065"),
}


class Found(NamedTuple):
    series: list[Series]
    # What the caller should know about how the text was read.
    notes: list[str]


def _take(text: str, pattern: str) -> tuple[str, bool]:
    """The text without the matches, and whether there were any."""
    text, count = re.subn(rf"\b(?:{pattern})\b", " ", text)
    return text, bool(count)


def _places(text: str) -> tuple[str, list[str]]:
    """Longest name first: "West Virginia" names neither Virginia nor the West."""
    found = []
    for name in sorted(PLACES, key=len, reverse=True):
        text, hit = _take(text, re.escape(name))
        if hit:
            found.append(PLACES[name])
    return text, list(dict.fromkeys(found))


def _singular(word: str) -> str:
    if word.endswith("ies") and len(word) > 4:
        return word[:-3] + "y"
    if word.endswith("sses"):
        return word[:-2]
    if word.endswith("s") and not word.endswith("ss") and len(word) > 3:
        return word[:-1]
    return word


def _words(text: str) -> list[str]:
    return [_singular(word) for word in re.findall(r"[a-z0-9]+", text.lower())]


@cache
def _titles() -> dict[str, tuple[frozenset[str], tuple[str, ...]]]:
    """Per occupation: the words of its title, and the short names a question uses.

    "Police and Sheriff's Patrol Officers" has none but itself; "Accountants and
    Auditors" has each half; what follows a comma is a qualifier.
    """
    result = {}
    for code, title in OCCUPATIONS.items():
        name = title.split(",")[0]
        halves = name.split(" and ")
        names = halves if all(" " not in half for half in halves) else [name]
        # "Managers, All Other" is what is left over, not managers in general.
        if "All Other" in title or code.endswith("0000"):
            names = [title]
        result[code] = (
            frozenset(_words(title)),
            tuple(" ".join(_words(name)) for name in names),
        )
    return result


def named_occupations(text: str) -> list[str]:
    """Codes of the occupations a text names outright. Longer names win."""
    codes = re.findall(r"\b\d\d-\d{4}\b", text)
    found = [code for code in codes if code in OCCUPATIONS]
    joined = f" {' '.join(_words(text))} "
    names: dict[str, tuple[str, ...]] = {}
    for code, (_, short) in _titles().items():
        for name in short:
            names[name] = (*names.get(name, ()), code)
    names |= {" ".join(_words(alias)): codes for alias, codes in ALIASES.items()}
    for name in sorted(names, key=len, reverse=True):
        if f" {name} " in joined:
            joined = joined.replace(f" {name} ", " | ")
            found += names[name]
    return list(dict.fromkeys(found))


def _similar_occupations(text: str, *, partial: bool) -> list[str]:
    """Codes whose title shares words with the text, closest title first."""
    wanted = set(_words(text)) - FILLER
    if not wanted:
        return []
    scored = []
    for code, (words, _) in _titles().items():
        hits = len(wanted & words)
        if hits == len(wanted) or (partial and hits):
            scored.append((-hits, len(words), code))
    return [code for *_, code in sorted(scored)]


def _headline(text: str) -> list[Series]:
    words = re.findall(r"[a-z0-9]+", text)
    scored = []
    for series in SERIES:
        known = set(
            re.findall(
                r"[a-z0-9]+",
                f"{series.series_id} {series.title} {series.keywords}".lower(),
            )
        )
        score = sum(word in known for word in words)
        if score or not words:
            scored.append((score, series))
    scored.sort(key=lambda pair: -pair[0])
    return [series for _, series in scored]


def _described(series_ids: list[str]) -> list[Series]:
    return [s for s in map(describe, series_ids) if s is not None]


def turnover_series(text: str) -> Found:
    """Job openings, hires, quits and layoffs, by industry or by state."""
    text = questions.only_states(text).lower()
    every_state = bool(EVERY_STATE.search(text))
    text, places = _places(text)
    measures = []
    for code, pattern in TURNOVER_WORDS.items():
        text, hit = _take(text, pattern)
        if hit:
            measures.append(code)
    if not measures:
        if not re.search(r"\bjolts\b", text):
            return Found([], [])
        measures = list(TURNOVER_WORDS)
    industries = []
    for code, pattern in INDUSTRY_WORDS.items():
        # "nondurable goods" holds "durable goods", so longer patterns are not enough.
        if code == "320000" and re.search(r"\bnon-?durable", text):
            continue
        text, hit = _take(text, pattern)
        if hit:
            industries.append(code)

    notes = []
    places = [place for place in places if place not in PUERTO_RICO]
    if every_state:
        places, measures = list(STATES), measures[:1]
    if places and industries:
        notes.append(
            "JOLTS has no figures for an industry within a state: these are the "
            "industry for the whole country and the state for all industries."
        )
    units = "R" if len(places) > FEW_PLACES else "RL"
    ids = [
        turnover_id(measure, unit, industry=industry)
        for industry in industries or ([] if places else ["000000"])
        for measure in measures
        for unit in units
    ]
    ids += [
        turnover_id(measure, unit, place=place)
        for place in places
        for measure in measures
        for unit in units
    ]
    if any(place in STATES for place in places):
        notes.append(STATE_TURNOVER_NOTE)
    return Found(_described(ids), notes)


def local_series(text: str) -> Found:
    """Unemployment and the labor force by state. Empty when no state is named."""
    text = questions.only_states(text).lower()
    every_state = bool(EVERY_STATE.search(text))
    text, places = _places(text)
    measures = []
    for code, pattern in LOCAL_WORDS.items():
        text, hit = _take(text, pattern)
        if hit:
            measures.append(code)
    states = list(STATES) if every_state else [p for p in places if p not in REGIONS]
    if every_state:
        measures = measures[:1]
    ids = [local_id(measure, state) for state in states for measure in measures]
    return Found(_described(ids), [])


def _wage_ids(codes: list[str], text: str) -> list[str]:
    every_state = bool(EVERY_STATE.search(text))
    _, places = _places(text)
    states: list[str | None] = [p for p in places if p not in REGIONS]
    if every_state:
        states, codes = list(STATES), codes[:1]
    if not states:
        states = [None]
    measures = ["13", "04", "08", "01"] if len(states) <= FEW_PLACES else ["13"]
    if re.search(r"\bpercentiles?\b", text):
        measures = ["11", "12", "13", "14", "15"]
    return [
        wages_id(measure, code, state)
        for code in codes
        for state in states
        for measure in measures
    ]


def wage_series(text: str) -> Found:
    """Wages and employment of the occupations a text names outright."""
    text = questions.only_states(text)
    codes = named_occupations(text)[:MAX_OCCUPATIONS]
    return Found(_described(_wage_ids(codes, text.lower())), [])


def county_jobs_series(text: str) -> Found:
    """Jobs, wages and establishments of the counties a text names."""
    # The "Cook" in "Cook County" is no occupation.
    occupation = bool(named_occupations(county_search.without_places(text)))
    ids, notes = county_search.find_jobs(text, occupation=occupation)
    return Found(_described(ids), notes)


def county_unemployment_series(text: str) -> Found:
    """Unemployment and the labor force of the counties a text names."""
    ids, notes = county_search.find_unemployment(text)
    return Found(_described(ids), notes)


def county_series(text: str) -> Found:
    """All that BLS has here on the counties a text names."""
    people, jobs = county_unemployment_series(text), county_jobs_series(text)
    notes = list(dict.fromkeys(people.notes + jobs.notes))
    return Found(people.series + jobs.series, notes)


# Live replies of 2026-12-23: regions reach 2026-10, states 2025-12.
STATE_TURNOVER_NOTE = (
    "Job openings and turnover for a state come out once a year, in July, so they end "
    "well before the national and regional ones, which are monthly."
)


def find(query: str) -> Found:
    """Every series that fits the query, closest first."""
    county = county_series(query)
    if county.series:
        # The figures of the state or the nation are not those of the county.
        return county
    named = [city.name for city in questions.cities(query)]
    text = questions.only_states(query).lower()
    headline = _headline(text)
    if not text.strip():
        return Found(headline, [])
    turnover, local = turnover_series(text), local_series(text)

    asks_wages = bool(WAGE_WORDS.search(text))
    codes = named_occupations(text)
    if not codes and (asks_wages or not (headline or turnover.series or local.series)):
        rest, _ = _places(WAGE_WORDS.sub(" ", EVERY_STATE.sub(" ", text)))
        codes = _similar_occupations(rest, partial=False)
        codes = codes or (
            _similar_occupations(rest, partial=True) if asks_wages else []
        )
    if turnover.series and not asks_wages:
        codes = []
    notes = county.notes + turnover.notes + local.notes
    if named:
        notes.append(f"None of these is for {'; '.join(named)}: there are no cities.")
    if len(codes) > MAX_OCCUPATIONS:
        others = [f"{c} {OCCUPATIONS[c]}" for c in codes[MAX_OCCUPATIONS:][:20]]
        notes.append("More occupations fit: " + "; ".join(others) + ".")
    wages = _described(_wage_ids(codes[:MAX_OCCUPATIONS], text))

    detail = [*wages, *turnover.series, *local.series]
    general = not (wages or local.series or _names_detail(text))
    ordered = [*headline, *detail] if general else [*detail, *headline]
    return Found(list({s.series_id: s for s in ordered}.values()), notes)


def _names_detail(text: str) -> bool:
    """Whether a turnover question names a place or an industry."""
    text, places = _places(text)
    return bool(
        places
        or EVERY_STATE.search(text)
        or any(re.search(rf"\b(?:{p})\b", text) for p in INDUSTRY_WORDS.values())
    )
