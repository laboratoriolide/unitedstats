import re

from fastmcp.tools import tool

from unitedstats.core.search import closest
from unitedstats.planner.everyday import plain
from unitedstats.planner.nearest import nearest
from unitedstats.planner.notes import Planned, notes
from unitedstats.planner.schemas import (
    ClosestTool,
    NotCovered,
    QueryPlan,
    Step,
    TopicMatch,
)
from unitedstats.planner.spanish import to_english
from unitedstats.planner.topics import NOT_COVERED, TOPICS, Gap, Topic, steps_for

# A question is a sentence or two. Longer text is cut, so it cannot stall the server.
MAX_QUESTION_CHARS = 2_000

GUIDANCE = (
    (
        "Run the steps with call_tool. Report each figure with its units, reference "
        "period, seasonal adjustment and citation."
    ),
    ("Before replying, pass every figure to check_answer and correct what it reports."),
    (
        "After giving figures, offer reproduce_code with the same tool and arguments. "
        "Its as_of keeps the figures of a paper the same after a revision."
    ),
)


def _hits(entry: Topic | Gap, text: str) -> list[str]:
    """The words of the question that belong to the entry."""
    if entry.unless:
        text = re.sub(entry.unless, " ", text)
    hits = [
        term
        for term in entry.terms
        if re.search(rf"\b{re.escape(term)}(?:s|es)?\b", text)
    ]
    asked = entry.asks(text) if entry.asks else ""
    return hits if not asked or asked in hits else [*hits, asked]


@tool(annotations={"readOnlyHint": True, "openWorldHint": False})
def plan_query(question: str) -> QueryPlan:
    """Plan which calls answer a question about US official statistics.

    Use it first for any question that needs US figures. It returns the tools to
    call, with their arguments filled in, the mistakes to avoid with those figures,
    and the parts of the question this server has no data for yet. It matches the
    question against a fixed map and contacts no agency. To find one tool, use
    search_tools instead. The question can be in English or Spanish.
    """
    asked = question[:MAX_QUESTION_CHARS]
    read_as = to_english(asked)
    question = plain(read_as)
    # "New York Fed" names the bank, not the state.
    text = question.lower().replace("new york fed", "ny fed")
    # A trade deficit is not the budget deficit.
    text = text.replace("trade deficit", "trade balance")

    matched = []
    for topic in TOPICS:
        hits = _hits(topic, text)
        if hits:
            matched.append((hits, Planned(topic, steps_for(topic, question))))
    found_gaps = [gap for gap in NOT_COVERED if _hits(gap, text)]
    guessed = None if matched or found_gaps else nearest(question)
    if guessed:
        entry, shared = guessed
        if isinstance(entry, Topic):
            # With a word of the topic, its steps know what to look for: a question that
            # says "can't find work" gets the unemployment of its state.
            named = f"{question} {entry.terms[0]}" if entry.terms else question
            matched.append((shared, Planned(entry, steps_for(entry, named))))
        else:
            found_gaps.append(entry)
    # A longer phrase says more: "job openings" outranks the "job" inside it.
    matched.sort(key=lambda match: -len(" ".join(match[0]).split()))
    plan = [planned for _, planned in matched]
    topics = [
        TopicMatch(
            label=topic.label,
            matched_terms=hits,
            steps=[
                Step(tool=s.tool, purpose=s.purpose, arguments=s.arguments)
                for s in steps
            ],
            caveats=list(topic.caveats),
        )
        for hits, (topic, steps) in matched
    ]
    gaps = [
        NotCovered(label=gap.label, agency=gap.agency, url=gap.url)
        for gap in found_gaps
    ]

    guidance = list(GUIDANCE) if topics else []
    if sum(step.tool.startswith("bls_") for t in topics for step in t.steps) > 1:
        guidance.append(
            "Each BLS call counts against a daily allowance shared by everyone. Skip "
            "the steps you do not need, and join the series of the others in one call, "
            "up to 25 IDs."
        )
    guidance += notes(question, plan)
    if gaps:
        guidance.append(
            "For what is listed in not_covered, say this server does not have it and "
            "name the agency. Do not fill it in from memory."
        )
    near = []
    if guessed:
        guidance.append(
            f"No phrase of the question is in the map. {guessed[0].label!r} is a guess, "
            f"from these words: {', '.join(guessed[1])}. If it is not what the question "
            "asks, use one of closest_tools or search_tools instead."
        )
    if guessed or not topics and not gaps:
        near = [
            ClosestTool(tool=t.name, description=(t.description or "").split("\n")[0])
            for t in closest.to(question)
        ]
    if not topics and not gaps:
        guidance.append(
            "Nothing in the map matched. closest_tools only share words with the "
            "question: use one if its description fits, after reading its arguments "
            "with search_tools. If none fits, try search_tools with the topic in a few "
            "words. If that finds nothing, say this server does not cover it."
        )
    if read_as != asked:
        guidance.append(
            "The plan was made from `read_as`, a word-by-word reading of the question. If "
            "it lost a topic, a place or a date, call plan_query again in English."
        )
    return QueryPlan(
        question=asked,
        read_as=read_as if read_as != asked else None,
        topics=topics,
        not_covered=gaps,
        closest_tools=near,
        guidance=guidance,
    )
