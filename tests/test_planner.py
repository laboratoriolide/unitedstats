import asyncio

import pytest

from unitedstats.bls.series import BY_ID
from unitedstats.planner.tools import plan_query
from unitedstats.planner.topics import TOPICS
from unitedstats.reproduce.tools import reproduce_code
from unitedstats.server import mcp


@pytest.mark.parametrize(
    "question, label",
    [
        ("What was the US unemployment rate?", "Unemployment and participation"),
        ("How many jobs did the US add in September?", "Payroll jobs"),
        ("How did consumer prices change?", "Consumer prices and inflation"),
        ("How many job openings are there?", "Job openings and quits"),
        ("What is employment in the US?", "Payroll jobs"),
        ("Are wages rising?", "Wages and hours"),
        ("How fast did real GDP grow?", "GDP and economic growth"),
        ("What is core PCE inflation?", "Consumer spending and PCE inflation"),
        ("What is the saving rate?", "Personal income and saving"),
        ("Which states had the highest price levels?", "Price levels by state"),
        ("How was it originally reported?", "Revisions and past versions of a figure"),
    ],
)
def test_best_topic(question, label):
    assert plan_query(question).topics[0].label == label


def test_uncovered_question_names_the_agency():
    plan = plan_query("What is the federal funds rate?")
    assert not plan.topics
    assert plan.not_covered[0].agency == "Federal Reserve Board"
    assert "Do not fill it in from memory" in plan.guidance[0]


def test_minimum_wage_is_not_answered_with_average_pay():
    assert plan_query("What is the minimum wage?").not_covered


def test_state_is_flagged_as_national_data():
    guidance = " ".join(plan_query("Unemployment in Texas and Ohio").guidance)
    assert "Ohio, Texas" in guidance and "national" in guidance


def steps(question):
    return [(s.tool, s.arguments) for s in plan_query(question).topics[0].steps]


def test_state_questions_get_state_steps():
    iowa = steps("Did personal income in Iowa rise after adjusting for prices?")
    assert iowa[0] == (
        "bea_get_state_data",
        {"table": "SARPI", "line": 1, "percent_change": True, "states": ["Iowa"]},
    )
    ranking = steps("Which state has the highest GDP?")
    assert ranking[0] == ("bea_get_state_data", {"table": "SQGDP11", "line": 1})
    assert steps("GDP of the United States")[0][0] == "bea_get_table"
    assert steps("What is the state of GDP growth?")[0][0] == "bea_get_table"
    assert steps("GDP of West Virginia")[0][1]["states"] == ["West Virginia"]


def test_unmatched_question_says_so():
    plan = plan_query("Who won the game?")
    assert not plan.topics and not plan.not_covered and plan.guidance


def test_plans_only_name_real_tools_and_series():
    for step in (step for topic in TOPICS for step in topic.steps):
        assert asyncio.run(mcp.get_tool(step.tool)) is not None
        assert set(step.arguments.get("series_ids", [])) <= set(BY_ID)


def test_plans_only_use_arguments_the_bea_tools_take():
    for topic in TOPICS:
        for step in (*topic.steps, *topic.state_steps):
            if step.tool.startswith("bea_"):
                assert reproduce_code(step.tool, step.arguments).scripts
