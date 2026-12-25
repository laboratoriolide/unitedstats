"""Finds the jobs, wages and unemployment of the counties that a text names.

Jobs and wages are those of the Quarterly Census of Employment and Wages (QCEW), and
unemployment that of the Local Area Unemployment Statistics (LAUS).
"""

import re
import unicodedata

from unitedstats.bls.catalogue import (
    ALL_JOBS,
    ANNUAL_PAY,
    ESTABLISHMENTS,
    JOBS,
    PAYROLL,
    PRIVATE,
    PUERTO_RICO,
    SECTORS,
    STATES,
    WEEKLY_WAGE,
    area_name,
    county_jobs_id,
    county_local_id,
    former_connecticut_county,
)
from unitedstats.bls.counties import COUNTIES
from unitedstats.census import questions

# With no state, more counties than this share the name for the answer to be of use.
MAX_NAMESAKES = 3
MAX_COUNTIES = 25

# In this order: each match is removed, so "total wages" is not read as "wages".
MEASURES = {
    PAYROLL: r"total (?:wages|payrolls?)(?: paid)?|wage bill",
    ANNUAL_PAY: r"(?:annual|yearly) (?:pay|wages?|earnings)|salar(?:y|ies)",
    WEEKLY_WAGE: r"wages?|pay|pays|paid|earn(?:s|ed|ings)?|mak(?:e|es|ing)",
    ESTABLISHMENTS: r"establishments?|business(?:es)?|employers?|firms?|companies",
    JOBS: r"jobs?|employment|employ(?:s|ed|ees?)?|workers?|work|works|payrolls?|hiring",
}
# Group -> words for all of it, and words for a part of it.
GROUPS = {
    "5101": (r"goods[- ]producing", None),
    "5102": (r"service[- ]providing|services? sector", None),
    "51021": (
        r"trade, transportation,? and utilities",
        r"retail|wholesale|transportation|warehous(?:e|es|ing)|utilities",
    ),
    "51024": (
        r"professional and business services",
        r"professional services|business services",
    ),
    "51025": (
        r"(?:private )?education and health(?: services| care)?",
        r"health ?care|hospitals?|social assistance|private education",
    ),
    "51026": (
        r"leisure and hospitality|hospitality|leisure",
        (
            r"restaurants?|hotels?|food services?|accommodation|arts|recreation"
            r"|entertainment"
        ),
    ),
    "51023": (
        r"financial (?:activities|sector|services)",
        r"finance|insurance|banking|real estate",
    ),
    "51011": (
        r"natural resources(?: and mining)?",
        r"mining|logging|oil(?: and gas)?|agricultur(?:e|al)|farming",
    ),
    "51012": (r"construction", None),
    "51013": (
        r"manufacturing|factor(?:y|ies)",
        r"(?:non-?)?durable goods",
    ),
    "51022": (r"information (?:sector|industry|services)", None),
    "51027": (r"other services", None),
    "110": (r"federal(?: government)?", None),
    "210": (r"state government", None),
    "310": (r"local government", None),
    PRIVATE: (r"private(?: sector| employers?| companies)?", None),
}
GOVERNMENT = re.compile(r"\b(?:government|public sector)\b")
STATE_AND_LOCAL = re.compile(r"\bstate and local(?: government)?\b")
EVERY_INDUSTRY = re.compile(
    r"\b(?:(?:by|each|every|which|what|biggest|largest|main|top) (?:\w+ )?"
    r"(?:industry|industries|sectors?))\b"
)
# What neither program has for counties. "Unemployment benefits" are no survey figure.
NOT_BY_COUNTY = re.compile(
    r"\b(?:(?:labou?r force )?participation(?: rates?)?|underemploy\w*"
    r"|employment[- ](?:to[- ])?population(?: ratio)?"
    r"|(?:unemployment|jobless) (?:insurance|benefits?|claims?|checks?))\b"
)
# In LAUS. The nation has only the rate here, from its own survey.
UNEMPLOYMENT = {
    "03": r"unemployment(?: rates?)?|jobless(?:ness)?(?: rates?)?",
    "04": r"unemployed(?: people| persons| workers?| residents)?",
    "05": r"employed residents|residents (?:employed|with (?:a )?jobs?|who work)",
    "06": r"labou?r force",
}
NATIONAL_RATE = "LNU04000000"

# What a county may be compared with.
ITS_STATE = re.compile(
    r"\bthe (?:whole |entire )?state\b|\bstate ?wide\b|\bstate average\b"
)
NATION = re.compile(
    r"\bnation\w*\b|\bcountry\b|\bunited states\b|\bthe usa?\b|\bu\.s\.(?!\w)"
)

COVERAGE_NOTE = (
    "The county series are from the Quarterly Census of Employment and Wages: jobs by "
    "where the work is, not where people live, without the self-employed. They come out "
    "about five months after the quarter and are not seasonally adjusted, so compare a "
    "month or quarter with the same one of another year. The changes in the BLS news "
    "release can differ, because BLS corrects them for employers that changed county."
)
RANKING_NOTE = (
    "This server cannot rank the counties: BLS gives up to 25 series per call. Ask for "
    "counties by name, or point to the tables of BLS, "
)
JOBS_RANKING_NOTE = (
    "BLS gives up to 25 series per call, so its tools cannot rank the counties. "
    "census_get_county_business ranks all of them by jobs, payroll or pay per job."
)
UNEMPLOYMENT_TABLES = "https://www.bls.gov/lau/."
RESIDENCE_NOTE = (
    "County unemployment is from the Local Area Unemployment Statistics: people by where "
    "they live, not where the jobs are. It is not seasonally adjusted, so compare a month "
    "with the same one of another year. The newest month is preliminary, and October 2025 "
    "has no figure."
)
NO_PARTICIPATION_NOTE = (
    "For counties BLS has the unemployment rate, the unemployed, the employed and the "
    "labor force. It has no participation rate, no employment-population ratio and no "
    "underemployment. Claims for "
    "unemployment benefits come from the Department of Labor."
)
CONNECTICUT_REGIONS_NOTE = (
    "BLS gives the unemployment of Connecticut by planning region, not by county. Name "
    "the region, as in 'Capitol Planning Region, Connecticut'."
)
CONNECTICUT_NOTE = (
    "BLS has Connecticut's eight counties up to 2023, and its nine planning regions from "
    "2024. Do not compare one with the other."
)
OCCUPATION_NOTE = "BLS has no wages by occupation for counties."


def _fold(text: str) -> str:
    """In small letters and without accents: 'Doña Ana' -> 'dona ana'."""
    text = unicodedata.normalize("NFKD", text)
    kept = "".join(c for c in text if not unicodedata.combining(c))
    return " ".join(
        kept.replace("\N{RIGHT SINGLE QUOTATION MARK}", "'").split()
    ).lower()


def _codes() -> dict[str, list[str]]:
    """Each name, alone and with its state, and the counties that have it."""
    found: dict[str, list[str]] = {}
    for code, name in COUNTIES.items():
        found.setdefault(_fold(name), []).append(code)
        found[_fold(area_name(code) or "")] = [code]
    return found


CODES = _codes()
# "Baltimore city" or "Capitol Planning Region", which a question names in full.
OTHER_NAMES = [
    (_fold(name), _fold((STATES | PUERTO_RICO)[code[:2]]), code)
    for code, name in COUNTIES.items()
    if not name.endswith((" County", " Parish"))
]


def named_counties(text: str) -> tuple[list[str], list[str]]:
    """The codes of the counties a text names, and the names that are not clear."""
    codes, unclear = [], []
    for name in questions.counties(text):
        found = CODES.get(_fold(name), [])
        if 1 <= len(found) <= MAX_NAMESAKES:
            codes += found
        else:
            unclear.append(name)
    plain = _fold(questions.spell_out(text))
    states = {_fold(name) for name in questions.states(text)}
    for name, state, code in OTHER_NAMES:
        fits = len(CODES[name]) == 1 or state in states
        if name in plain and fits and re.search(rf"\b{re.escape(name)}\b", plain):
            codes.append(code)
    return list(dict.fromkeys(codes)), unclear


def _sectors(text: str) -> tuple[list[str], list[str]]:
    """The owners or industry groups a text names, and a note for each wider one."""
    if EVERY_INDUSTRY.search(text):
        groups = [s for s in SECTORS if len(s) == 5]
        return [*groups, "110", "210", "310"], []
    sectors, notes = [], []
    if STATE_AND_LOCAL.search(text):
        sectors += ["210", "310"]
        text = STATE_AND_LOCAL.sub(" ", text)
    for sector, (whole, part) in GROUPS.items():
        text, exact = re.subn(rf"\b(?:{whole})\b", " ", text)
        inside = re.search(rf"\b(?:{part})\b", text) if part else None
        if inside:
            text = text.replace(inside[0], " ")
            notes.append(
                f"By county this server has broad groups only: {inside[0]} is inside "
                f"{SECTORS[sector]}. Give the figure as the group's."
            )
        if exact or inside:
            sectors.append(sector)
    if GOVERNMENT.search(text):
        sectors += ["110", "210", "310"]
    named = list(dict.fromkeys(sectors))
    # "Private construction" is one thing.
    if len(named) > 1 and PRIVATE in named:
        named.remove(PRIVATE)
    return named, notes


def _measures(text: str) -> list[str]:
    found = []
    for measure, words in MEASURES.items():
        text, hits = re.subn(rf"\b(?:{words})\b", " ", text)
        if hits:
            found.append(measure)
    return sorted(found)


def _wider_areas(text: str, subject: str, codes: list[str]) -> list[str]:
    """The states and the nation, if the text compares the counties with them."""
    wider = []
    if ITS_STATE.search(subject):
        wider += [f"{code[:2]}000" for code in codes]
    by_name = {name: code for code, name in (STATES | PUERTO_RICO).items()}
    # The "Maryland" of "Baltimore city, Maryland" is only where it is.
    where = {code[:2] for code in codes if code in {other for *_, other in OTHER_NAMES}}
    named = [by_name[name] for name in questions.states_alone(text)]
    wider += [f"{state}000" for state in named if state not in where]
    if NATION.search(subject):
        wider.append("US000")
    return list(dict.fromkeys(wider))


def without_places(text: str) -> str:
    """So that the "Business" or "Sales" in a name is not read as a subject."""
    text = questions.spell_out(text)
    for name in questions.counties(text):
        text = text.replace(name, " ").replace(name.split(",")[0], " ")
    return text.lower()


def _unclear_note(names: list[str]) -> list[str]:
    if not names:
        return []
    return [
        (
            f"No single county fits {', '.join(names)}. Write it with its state, as in "
            "'Harris County, Texas'."
        )
    ]


def _asks_to_rank(text: str) -> bool:
    return questions.asks_which(text, "county") or questions.names_level(text, "county")


def _unemployment_measures(subject: str) -> tuple[list[str], str]:
    """The measures a text asks for, and the text without them."""
    found = []
    subject = NOT_BY_COUNTY.sub(" ", subject)
    for measure, words in UNEMPLOYMENT.items():
        subject, hits = re.subn(rf"\b(?:{words})\b", " ", subject)
        if hits:
            found.append(measure)
    return found, subject


def find_unemployment(text: str) -> tuple[list[str], list[str]]:
    """Series IDs on the unemployment of the counties a text names, and notes."""
    codes, unclear = named_counties(text)
    subject = without_places(text)
    missing = [NO_PARTICIPATION_NOTE] if NOT_BY_COUNTY.search(subject) else []
    measures, _ = _unemployment_measures(subject)
    if not codes and not unclear:
        if not _asks_to_rank(text) or not (measures or missing):
            return [], []
        return [], missing or [RANKING_NOTE + UNEMPLOYMENT_TABLES]
    if not measures:
        return [], missing
    kept = [code for code in codes if not former_connecticut_county(code)]
    notes = ([RESIDENCE_NOTE] if kept else []) + missing + _unclear_note(unclear)
    if kept != codes:
        notes.append(CONNECTICUT_REGIONS_NOTE)
    if not kept:
        return [], notes
    areas = [*kept[:MAX_COUNTIES], *_wider_areas(text, subject, kept)]
    ids = [
        county_local_id(measure, area)
        for area in areas
        for measure in measures
        if area != "US000"
    ]
    if "US000" in areas and "03" in measures:
        ids.append(NATIONAL_RATE)
    return ids, notes


def find_jobs(text: str, *, occupation: bool) -> tuple[list[str], list[str]]:
    """Series IDs on the jobs and wages of the counties a text names, and notes.

    `occupation`: the text names one, whose pay the QCEW does not have.
    """
    codes, unclear = named_counties(text)
    whole = without_places(text)
    of_people, subject = _unemployment_measures(whole)
    measures = _measures(subject)
    if not measures and (of_people or NOT_BY_COUNTY.search(whole)):
        return [], []
    if not codes and not unclear:
        ranks = measures and _asks_to_rank(text)
        return [], [JOBS_RANKING_NOTE] if ranks else []
    if occupation:
        measures = [m for m in measures if m not in (WEEKLY_WAGE, ANNUAL_PAY)]
        if not measures:
            return [], [OCCUPATION_NOTE]
    notes = ([COVERAGE_NOTE] if codes else []) + _unclear_note(unclear)
    if any(code.startswith("09") for code in codes):
        notes.append(CONNECTICUT_NOTE)
    sectors, wider = _sectors(subject)
    notes += wider
    ids = [
        county_jobs_id(measure, code, sector)
        for code in [*codes[:MAX_COUNTIES], *_wider_areas(text, subject, codes)]
        for sector in sectors or [ALL_JOBS]
        for measure in measures or [JOBS, WEEKLY_WAGE]
    ]
    return ids, notes
