import re

from fastmcp.tools import tool

from unitedstats.bls.catalogue import describe
from unitedstats.census import questions
from unitedstats.planner.schemas import NotCovered, QueryPlan, Step, TopicMatch
from unitedstats.planner.spanish import to_english
from unitedstats.planner.topics import NOT_COVERED, TOPICS, PlanStep

# A question is a sentence or two. Longer text is cut, so it cannot stall the server.
MAX_QUESTION_CHARS = 2_000

GUIDANCE = (
    (
        "Run the steps with call_tool. Report each figure with its units, reference "
        "period, seasonal adjustment and citation."
    ),
    ("Before replying, pass every figure to check_answer and correct what it reports."),
    "After giving figures, offer reproduce_code with the same tool and arguments.",
)


def _hits(terms: tuple[str, ...], text: str) -> list[str]:
    return [t for t in terms if re.search(rf"\b{re.escape(t)}(?:s|es)?\b", text)]


def _names_state(steps: tuple[PlanStep, ...]) -> bool:
    """Whether some step asks for a state's series."""
    titles = [
        series.title
        for step in steps
        for series in map(describe, step.arguments.get("series_ids", []))
        if series
    ]
    return any(questions.states(title) for title in titles)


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
    question = to_english(asked)
    # "New York Fed" names the bank, not the state.
    text = question.lower().replace("new york fed", "ny fed")
    # A trade deficit is not the budget deficit.
    text = text.replace("trade deficit", "trade balance")

    states = sorted(questions.states(text))
    topics = []
    national = []
    for topic in TOPICS:
        hits = _hits(topic.terms, text)
        if hits:
            steps = topic.steps + (topic.build(question) if topic.build else ())
            uses_bls = any(step.tool.startswith("bls_") for step in steps)
            if states and uses_bls and not _names_state(steps):
                national.append(topic.label)
            topics.append(
                TopicMatch(
                    label=topic.label,
                    matched_terms=hits,
                    steps=[Step(**step._asdict()) for step in steps],
                    caveats=list(topic.caveats),
                )
            )
    # A longer phrase says more: "job openings" outranks the "job" inside it.
    topics.sort(key=lambda match: -len(" ".join(match.matched_terms).split()))
    gaps = [
        NotCovered(label=gap.label, agency=gap.agency, url=gap.url)
        for gap in NOT_COVERED
        if _hits(gap.terms, text)
    ]

    guidance = list(GUIDANCE) if topics else []
    if sum(step.tool.startswith("bls_") for t in topics for step in t.steps) > 1:
        guidance.append(
            "Each BLS call counts against a daily allowance shared by everyone. Skip "
            "the steps you do not need, and join the series of the others in one call, "
            "up to 25 IDs."
        )
    if national:
        guidance.append(
            f"The question names {', '.join(states)}, but the BLS series for "
            f"{'; '.join(national)} are national. Do not present them as state figures. "
            "bls_get_series accepts a state series ID if you have one."
        )
    if gaps:
        guidance.append(
            "For what is listed in not_covered, say this server does not have it and "
            "name the agency. Do not fill it in from memory."
        )
    if not topics and not gaps:
        guidance.append(
            "Nothing in the map matched. Try search_tools with the topic in a few "
            "words. If that finds nothing, say this server does not cover it."
        )
    if question != asked:
        guidance.append(
            "The plan was made from `read_as`, a word-by-word reading of the question. If "
            "it lost a topic, a place or a date, call plan_query again in English."
        )
    return QueryPlan(
        question=asked,
        read_as=question if question != asked else None,
        topics=topics,
        not_covered=gaps,
        guidance=guidance,
    )
