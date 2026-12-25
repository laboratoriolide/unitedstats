"""What a question asks for that the planned steps do not give.

Without these notes a national figure would pass for the one of a state, a city, a
foreign country or a group of people.
"""

import re
from typing import Any, NamedTuple

from unitedstats.bls import search
from unitedstats.bls.catalogue import county_of, describe
from unitedstats.census import questions
from unitedstats.planner.topics import PlanStep, Topic

SURVEY_TOOLS = {"census_get_acs", "census_get_report_table"}


class Planned(NamedTuple):
    topic: Topic
    steps: tuple[PlanStep, ...]


class Place(NamedTuple):
    name: str
    # A state, county, city or country.
    kind: str
    # How the arguments of a step may write it.
    forms: tuple[str, ...]


def named_places(question: str) -> list[Place]:
    return [
        *(Place(name, "state", (name,)) for name in questions.states_alone(question)),
        *(
            Place(name, "county", (name, name.split(",")[0]))
            for name in questions.counties(question)
        ),
        *(
            Place(city.name, "city", (city.name, *city.acs_names))
            for city in questions.cities(question)
        ),
        *(Place(name, "country", (name,)) for name in questions.countries(question)),
    ]


def _texts(value: Any) -> set[str]:
    if isinstance(value, dict):
        return {text for inner in value.values() for text in _texts(inner)}
    if isinstance(value, list):
        return {text for inner in value for text in _texts(inner)}
    return {value} if isinstance(value, str) else set()


def _series_ids(planned: Planned) -> set[str]:
    return _texts([s.arguments.get("series_ids", []) for s in planned.steps])


def _has_county_series(planned: Planned) -> bool:
    return any(county_of(name) for name in _series_ids(planned)) or any(
        step.tool == "census_get_county_business" for step in planned.steps
    )


def _gives(planned: Planned, place: Place) -> bool:
    texts = _texts([step.arguments for step in planned.steps])
    if texts & set(place.forms):
        return True
    if place.kind == "state" and (
        "all states" in texts or f"all counties in {place.name}" in texts
    ):
        return True
    # This step finds the line only. Its purpose holds the places to ask for next.
    searches = " ".join(
        f"{step.arguments['query']} {step.purpose}"
        for step in planned.steps
        if step.tool == "census_search_acs"
    )
    if any(form in searches for form in place.forms):
        return True
    titles = [series.title for series in map(describe, texts) if series]
    if place.kind == "city":
        # "Baltimore city, Maryland" is also a county.
        return any(form in title for form in place.forms for title in titles)
    return place.kind == "state" and any(
        place.name in questions.states(title) for title in titles
    )


def _place_note(kind: str, places: str, steps: list[PlanStep], topics: str) -> str:
    if kind == "country":
        return (
            f"The figures of {topics} are for the United States, not for {places}. If "
            "the question asks about that country itself, say that this server covers "
            "only the United States."
        )
    if kind == "state":
        note = (
            f"The question names {places}, but the steps of {topics} are national. Do "
            "not present them as state figures."
        )
        if any(step.tool.startswith("bls_") for step in steps):
            note += " bls_get_series accepts a state series ID if you have one."
        return note
    what = {"city": "cities", "county": "counties"}[kind]
    note = (
        f"The tools of {topics} do not take the names of {what}, so their steps are not "
        f"for {places}. Say so, and do not give the figure of the state or of the "
        "country in its place."
    )
    if any(step.tool.startswith("bls_") for step in steps):
        note += f" bls_get_series accepts the series ID of some {what} if you have one."
    return note


def place_notes(question: str, plan: list[Planned]) -> list[str]:
    # Topics that lack the same places share a note.
    missing: dict[tuple[str, bool, str], list[Planned]] = {}
    places = named_places(question)
    for planned in plan:
        for kind in ("state", "county", "city", "country"):
            if kind == "county" and planned.topic.by_county:
                continue  # `county_notes` says it.
            names = [
                p.name for p in places if p.kind == kind and not _gives(planned, p)
            ]
            by_hand = bool({kind, *names} & set(planned.topic.takes))
            if names:
                key = (kind, by_hand, ", ".join(sorted(names)))
                missing.setdefault(key, []).append(planned)
    notes = []
    for (kind, by_hand, names_text), topics in missing.items():
        labels = "; ".join(planned.topic.label for planned in topics)
        if by_hand:
            notes.append(f"Add {names_text} to the steps of {labels}.")
        else:
            steps = [step for planned in topics for step in planned.steps]
            notes.append(_place_note(kind, names_text, steps, labels))
    survey = [
        planned
        for planned in plan
        if any(step.tool in SURVEY_TOOLS for step in planned.steps)
        and not any(step.tool == "census_get_small_areas" for step in planned.steps)
    ]
    if survey and not places and questions.names_level(question, "county"):
        labels = "; ".join(planned.topic.label for planned in survey)
        notes.append(
            f"The steps of {labels} are national. census_get_acs lists counties one "
            "state at a time, as in 'all counties in Texas', with dataset '5-year'."
        )
    unclear = [p.name for p in places if p.kind == "county" and "," not in p.name]
    if unclear:
        notes.append(
            f"The question does not say the state of {', '.join(unclear)}, and several "
            "states can have a county of that name. Write it with its state, as in "
            "'Harris County, Texas', and say which one you used."
        )
    return notes


def county_notes(question: str, plan: list[Planned]) -> list[str]:
    """Why a topic that has county series gives none, when the question is of counties."""
    national = [p for p in plan if p.topic.by_county and not _has_county_series(p)]
    if not national:
        return []
    labels = "; ".join(planned.topic.label for planned in national)
    found = search.county_series(question)
    # With series, their own steps carry the notes.
    reasons = [] if found.series else list(found.notes)
    if not reasons and not questions.counties(question):
        return []
    return [
        *reasons,
        (
            f"The steps of {labels} are not for the counties of the question. Say so, "
            "and do not give the figure of the state or of the country in their place."
        ),
    ]


def year_notes(question: str, plan: list[Planned]) -> list[str]:
    """For the topics whose steps neither hold the years asked for nor explain it."""
    if not questions.period(question):
        return []
    undated = [
        planned.topic.label
        for planned in plan
        if not any(
            step.note
            or any(re.search("year|start|month|period", key) for key in step.arguments)
            for step in planned.steps
        )
    ]
    if not undated:
        return []
    note = (
        f"The steps of {'; '.join(undated)} do not hold the years of the question, and "
        "without them a tool gives its newest figures. Add them, as each tool's "
        "description says."
    )
    return [note]


GROUP = re.compile(
    r"\b(?:(?:black|white|asian|hispanic|native|young|older|disabled) "
    r"(?:americans?|people|persons|workers?|adults?|men|women)|african.americans?"
    r"|hispanics?|latin[oa]s?|asians|men|women|teen(?:ager)?s?|youth|veterans?"
    r"|by (?:race|sex|gender|age|education))\b"
)
# Codes from 90 on are governments, which most questions name for another reason.
INDUSTRY = re.compile(
    r"\b(?:(?:federal|(?:state and )?local|government|public sector) "
    r"(?:jobs?|workers?|employees|employment|payrolls?)|"
    + "|".join(words for code, words in search.INDUSTRY_WORDS.items() if code < "90")
    + r")\b"
)
NOT_AN_INDUSTRY = re.compile(r"\b(?:unemployment|health) insurance\b")


def overall_notes(question: str, plan: list[Planned]) -> list[str]:
    """For the topics that plan one total, whatever group or industry was named."""
    text = NOT_AN_INDUSTRY.sub(" ", question.lower())
    topics = [planned for planned in plan if planned.topic.overall]
    group, industry = GROUP.search(text), INDUSTRY.search(text)
    notes = []
    if group and topics:
        labels = "; ".join(planned.topic.label for planned in topics)
        notes.append(
            f"The question asks about {group[0]!r}, but the series planned for {labels} "
            "are the overall ones. BLS publishes some series by race, sex and age, and "
            "bls_search_series lists none of them: pass the ID to bls_get_series if you "
            "have it. Otherwise say that the figure is for everyone."
        )
    # The wages of an occupation, such as construction workers, are already its own.
    topics = [
        planned
        for planned in topics
        if not any(series_id.startswith("OEU") for series_id in _series_ids(planned))
        # Those of a county are already by industry.
        and not _has_county_series(planned)
    ]
    if industry and topics:
        labels = "; ".join(planned.topic.label for planned in topics)
        notes.append(
            f"The question names an industry ({industry[0]}), but the series planned for "
            f"{labels} cover the whole economy or the private sector. By industry, "
            "bls_search_series has only job openings, hires, quits and layoffs. Pass "
            "the ID of the industry's series to bls_get_series if you have it. "
            "Otherwise say that the figure is the overall one."
        )
    return notes


def notes(question: str, plan: list[Planned]) -> list[str]:
    # The documentation and the archive hold no figure of a place or a year.
    plan = [p for p in plan if not all(s.tool.startswith("us_") for s in p.steps)]
    of_steps = [step.note for planned in plan for step in planned.steps if step.note]
    return [
        *dict.fromkeys(of_steps),
        *place_notes(question, plan),
        *county_notes(question, plan),
        *overall_notes(question, plan),
        *year_notes(question, plan),
    ]
