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
        ("What was median household income in 2025?", "Household income"),
        (
            "What was the US goods trade balance with Ecuador in 2025?",
            "Trade in goods",
        ),
        (
            "What is the interest rate now?",
            "Federal funds and overnight interest rates",
        ),
        ("When was the last rate cut?", "Federal funds and overnight interest rates"),
        ("How big is the national debt?", "National debt"),
        (
            "What was the US deficit last year?",
            "Federal budget: receipts, spending and the deficit",
        ),
        ("What are interest payments now?", "Interest on the national debt"),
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


def test_trade_deficit_is_not_the_budget_deficit():
    plan = plan_query("What is the US trade deficit with China?")
    assert [topic.label for topic in plan.topics] == ["Trade in goods"]


def test_rate_on_the_debt_is_not_the_fed_rate():
    plan = plan_query("What is the average interest rate on the national debt?")
    assert plan.topics[0].label == "Interest on the national debt"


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


def steps(question):
    plan = plan_query(question)
    return {s.tool: s.arguments for topic in plan.topics for s in topic.steps}


@pytest.mark.parametrize(
    "question, tool, arguments",
    [
        (
            "What was the US goods trade balance with Ecuador in 2025?",
            "census_get_trade",
            {"partners": ["Ecuador"], "start_year": 2025, "end_year": 2025},
        ),
        (
            "Do we import more from South Korea or Mexico?",
            "census_get_trade",
            {"partners": ["South Korea", "Mexico"]},
        ),
        (
            "Did the Ecuadorian-origin population of the US grow between 2024 and 2025?",
            "census_get_acs",
            {
                "variables": ["B03001_021"],
                "geographies": ["United States"],
                "years": [2024, 2025],
            },
        ),
        (
            "What is the population of West Virginia?",
            "census_get_population",
            {"geographies": ["West Virginia"]},
        ),
        (
            "How did the population of Harris County, Texas change from 2020 to 2025?",
            "census_get_population",
            {"geographies": ["Harris County, Texas"], "years": [2020, 2025]},
        ),
        (
            "What is Miami-Dade County, Florida's population?",
            "census_get_population",
            {"geographies": ["Miami-Dade County, Florida"]},
        ),
        (
            "Which counties in Texas had the fastest population growth in 2025?",
            "census_get_population",
            {
                "geographies": ["all counties in Texas"],
                "rank_by": "percent_change",
                "years": [2025],
            },
        ),
        (
            "Which states lost the most population?",
            "census_get_population",
            {"geographies": ["all states"], "rank_by": "change", "lowest": True},
        ),
        (
            "What was median household income in 2025?",
            "census_get_report_table",
            {"table": 1, "row_contains": "All households"},
        ),
        (
            "What was median household income in 1990?",
            "census_get_report_table",
            {"table": 2, "row_contains": "ALL RACES"},
        ),
        ("What is the Gini index?", "census_get_report_table", {"table": 6}),
    ],
)
def test_census_steps_are_filled_in(question, tool, arguments):
    assert steps(question)[tool] == arguments


def test_state_income_uses_the_acs_only():
    found = steps("What is the median income in Texas?")
    assert list(found) == ["census_get_acs"]
    assert asyncio.run(mcp.get_tool("census_get_acs")) is not None
