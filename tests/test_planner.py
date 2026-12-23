import asyncio

import pytest

from unitedstats.bls.catalogue import describe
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


def test_state_is_flagged_as_national_data():
    guidance = " ".join(plan_query("Consumer prices in Texas and Ohio").guidance)
    assert "Ohio, Texas" in guidance and "national" in guidance


def planned_ids(question):
    steps = [s for t in plan_query(question).topics for s in t.steps]
    return [i for s in steps for i in s.arguments.get("series_ids", [])]


@pytest.mark.parametrize(
    "question, series_id",
    [
        ("Unemployment in Texas and Ohio", "LASST390000000000003"),
        ("What do registered nurses earn in California?", "OEUS060000000000029114113"),
        ("What is the job openings rate in health care?", "JTS620000000000000JOR"),
        ("How many people quit in Texas?", "JTS000000480000000QUL"),
    ],
)
def test_state_industry_and_occupation_series_are_planned(question, series_id):
    assert series_id in planned_ids(question)
    assert "are national" not in " ".join(plan_query(question).guidance)


def test_every_state_takes_three_calls_for_the_newest_figure():
    topic = plan_query("Which state has the highest unemployment rate?").topics[0]
    steps = [s for s in topic.steps if s.tool == "bls_get_latest"]
    assert [len(s.arguments["series_ids"]) for s in steps] == [25, 25, 1]


def test_wage_question_without_an_occupation_adds_none():
    assert not [i for i in planned_ids("How fast are wages growing?") if "OEU" in i]


def test_unmatched_question_says_so():
    plan = plan_query("Who won the game?")
    assert not plan.topics and not plan.not_covered and plan.guidance


def test_plans_only_name_real_tools_and_series():
    for step in (step for topic in TOPICS for step in topic.steps):
        assert asyncio.run(mcp.get_tool(step.tool)) is not None
        assert all(map(describe, step.arguments.get("series_ids", [])))
