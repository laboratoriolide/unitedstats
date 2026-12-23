import asyncio

import pytest

from unitedstats.bls.series import BY_ID
from unitedstats.planner.tools import plan_query
from unitedstats.planner.topics import TOPICS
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
        (
            "What is the interest rate now?",
            "Federal funds and overnight interest rates",
        ),
        ("When was the last rate cut?", "Federal funds and overnight interest rates"),
        ("How was it originally reported?", "Revisions and past versions of a figure"),
    ],
)
def test_best_topic(question, label):
    assert plan_query(question).topics[0].label == label


def test_uncovered_question_names_the_agency():
    plan = plan_query("How fast did real GDP grow?")
    assert not plan.topics
    assert plan.not_covered[0].agency == "Bureau of Economic Analysis"
    assert "Do not fill it in from memory" in plan.guidance[0]


def test_minimum_wage_is_not_answered_with_average_pay():
    assert plan_query("What is the minimum wage?").not_covered


def test_new_york_fed_is_not_the_state():
    plan = plan_query("What is the SOFR the New York Fed publishes?")
    assert plan.topics and "national" not in " ".join(plan.guidance)


def test_state_is_flagged_as_national_data():
    guidance = " ".join(plan_query("Unemployment in Texas and Ohio").guidance)
    assert "Ohio, Texas" in guidance and "national" in guidance


def test_unmatched_question_says_so():
    plan = plan_query("Who won the game?")
    assert not plan.topics and not plan.not_covered and plan.guidance


def test_plans_only_name_real_tools_and_series():
    for step in (step for topic in TOPICS for step in topic.steps):
        assert asyncio.run(mcp.get_tool(step.tool)) is not None
        assert set(step.arguments.get("series_ids", [])) <= set(BY_ID)
