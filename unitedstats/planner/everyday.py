"""Rewrites everyday English with the words the planner looks for.

It runs on every question, after `spanish.py`. An entry belongs here when the wording can
turn up in a question on any topic: "Californians" is a place, whatever they are asked
about. A wording that belongs to one topic goes in `wording.py`.
"""

import re

# What the people of a state are called -> the state. "Georgians" are far more often
# from the state than from the country. "Hawaiians" are left out: it is also a race.
STATE_PEOPLE = {
    "alabamian": "Alabama", "alaskan": "Alaska", "arizonan": "Arizona",
    "arkansan": "Arkansas", "californian": "California", "coloradan": "Colorado",
    "delawarean": "Delaware", "floridian": "Florida", "georgian": "Georgia",
    "idahoan": "Idaho", "illinoisan": "Illinois",
    "hoosier": "Indiana", "indianan": "Indiana", "iowan": "Iowa", "kansan": "Kansas",
    "kentuckian": "Kentucky", "louisianan": "Louisiana", "mainer": "Maine",
    "marylander": "Maryland", "michigander": "Michigan", "minnesotan": "Minnesota",
    "mississippian": "Mississippi", "missourian": "Missouri", "montanan": "Montana",
    "nebraskan": "Nebraska", "nevadan": "Nevada", "new jerseyan": "New Jersey",
    "new mexican": "New Mexico", "new yorker": "New York",
    "north carolinian": "North Carolina", "north dakotan": "North Dakota",
    "ohioan": "Ohio", "oklahoman": "Oklahoma", "oregonian": "Oregon",
    "pennsylvanian": "Pennsylvania", "rhode islander": "Rhode Island",
    "south carolinian": "South Carolina", "south dakotan": "South Dakota",
    "tennessean": "Tennessee", "texan": "Texas", "utahn": "Utah",
    "vermonter": "Vermont", "virginian": "Virginia", "washingtonian": "Washington",
    "west virginian": "West Virginia", "wisconsinite": "Wisconsin",
}  # fmt: skip
_PEOPLE = "|".join(sorted(STATE_PEOPLE, key=len, reverse=True))
_PEOPLE_OF_A_STATE = re.compile(rf"\b({_PEOPLE})s\b", re.IGNORECASE)
_PERSON_OF_A_STATE = re.compile(
    rf"\b(average|typical|median) ({_PEOPLE})\b", re.IGNORECASE
)

WORDS = (
    (r"\b(?:out of (?:work|a job)|without (?:work|a job|jobs))\b", "unemployed"),
    (r"\bjoblessness\b", "unemployment"),
    (r"\bkids\b", "children"),
    # The counties of New York City. "Manhattan, Kansas" is elsewhere.
    (r"\b(?:the )?bronx\b(?! county|,)", "Bronx County, New York"),
    (r"\bbrooklyn\b(?!,)", "Kings County, New York"),
    (r"\bmanhattan\b(?!,)", "New York County, New York"),
    (r"\bqueens\b(?! county|,)", "Queens County, New York"),
    (r"\bstaten island\b(?!,)", "Richmond County, New York"),
)


# "Seattle's King County" is King County. "Queen Anne's County" stays as it is.
_OWNER_OF_A_COUNTY = re.compile(
    r"\b([A-Z][\w.]+)['’]s (?=(?:[A-Z][\w.]+ ){1,2}County\b)"
)


def plain(question: str) -> str:
    question = _OWNER_OF_A_COUNTY.sub(r"\1, ", question)
    question = _PEOPLE_OF_A_STATE.sub(
        lambda match: f"people in {STATE_PEOPLE[match[1].lower()]}", question
    )
    question = _PERSON_OF_A_STATE.sub(
        lambda match: f"{match[1]} person in {STATE_PEOPLE[match[2].lower()]}", question
    )
    for pattern, words in WORDS:
        question = re.sub(pattern, words, question, flags=re.IGNORECASE)
    return question
