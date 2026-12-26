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
        ("Are wages rising?", "Wages and hours"),
        ("What is the US fertility rate?", "Births and fertility"),
        ("How many people died in Texas in 2025?", "Deaths and causes of death"),
        ("What is infant mortality now?", "Infant and maternal mortality"),
        ("What was median household income in 2025?", "Household income"),
        (
            "What was the US goods trade balance with Ecuador in 2025?",
            "Trade in goods",
        ),
        (
            "What is the interest rate now?",
            "Federal funds and overnight interest rates",
        ),
        (
            "What is the 10-year Treasury yield?",
            "Treasury yields and other market interest rates",
        ),
        ("How big is the national debt?", "National debt"),
        (
            "What was the US deficit last year?",
            "Federal budget: receipts, spending and the deficit",
        ),
        ("How much foreign aid goes to Ecuador?", "Federal contracts, grants and aid"),
        ("What are interest payments now?", "Interest on the national debt"),
        ("How much did home prices rise in Texas?", "House prices"),
        ("How much did FEMA pay in Florida?", "Disasters and federal disaster aid"),
        (
            "Is factory output growing?",
            "Industrial production and capacity utilization",
        ),
        ("How much credit card debt is there?", "Consumer credit"),
        (
            "How many Ecuadorians got a green card?",
            "Green cards and naturalizations",
        ),
        ("How many border encounters were there in 2026?", "Border encounters"),
        ("How many refugees arrived in 2024?", "Refugees and asylum"),
        ("How many people were deported?", "Deportations: removals and returns"),
        (
            "Which state has the highest adjusted gross income?",
            "Income and tax on tax returns, by state",
        ),
        ("Who is leaving California?", "Moves between states, from tax returns"),
        ("How many banks failed in 2009?", "Bank failures"),
        ("What are the largest banks?", "Banks: number, size and profits"),
        ("Who has the most bank deposits?", "Bank deposits and branches by place"),
        (
            "How many credit unions are there?",
            "Credit unions: number, members, size and profits",
        ),
        ("Will groceries cost more next year?", "Food prices"),
        (
            "What is farm income in Iowa?",
            "Farm income, sales, costs and subsidies",
        ),
        ("How many households go hungry?", "Food insecurity and hunger"),
        ("How was it originally reported?", "Revisions and past versions of a figure"),
        ("When is the next CPI report?", "Dates of the next releases"),
        ("What is the definition of gross rent?", "Definitions and methods"),
    ],
)
def test_best_topic(question, label):
    assert plan_query(question).topics[0].label == label


def test_uncovered_question_names_the_agency():
    plan = plan_query("How fast did real GDP grow?")
    assert not plan.topics
    assert plan.not_covered[0].agency == "Bureau of Economic Analysis"
    assert "Do not fill it in from memory" in plan.guidance[0]


def test_deportations_are_not_answered_with_encounters():
    plan = plan_query("How many people were deported?")
    assert [s.tool for t in plan.topics for s in t.steps] == [
        "dhs_get_removals_and_returns"
    ]
    assert "usually means removals" in " ".join(plan.topics[0].caveats)


def test_the_unauthorized_population_is_not_a_count():
    plan = plan_query("How many undocumented immigrants live in the US?")
    assert plan.not_covered[0].label.startswith("Unauthorized immigrant population")


def test_minimum_wage_is_not_answered_with_average_pay():
    assert plan_query("What is the minimum wage?").not_covered


def test_new_york_fed_is_not_the_state():
    plan = plan_query("What is the SOFR the New York Fed publishes?")
    assert plan.topics and "national" not in " ".join(plan.guidance)


def test_trade_deficit_is_not_the_budget_deficit():
    plan = plan_query("What is the US trade deficit with China?")
    assert [topic.label for topic in plan.topics] == ["Trade in goods"]


def test_spending_in_a_place_is_planned_next_to_the_budget():
    plan = plan_query("How much was federal spending in Texas in 2024?")
    assert [topic.label for topic in plan.topics] == [
        "Federal budget: receipts, spending and the deficit",
        "Federal contracts, grants and aid",
    ]
    assert plan.topics[1].steps[0].arguments["state"] == "Texas"


def test_rate_on_the_debt_is_not_the_fed_rate():
    plan = plan_query("What is the average interest rate on the national debt?")
    assert plan.topics[0].label == "Interest on the national debt"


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


def test_moves_are_planned_for_the_states_named():
    def steps(question):
        topics = plan_query(question).topics
        topic = next(t for t in topics if t.label.startswith("Moves"))
        return [(s.tool, s.arguments) for s in topic.steps]

    between = steps("How many people moved from California to Texas in 2024?")
    assert between[0] == (
        "irs_get_migration_flows",
        {"state": "California", "other_states": ["Texas"], "years": [2024]},
    )
    ranks = [a["rank_by"] for _, a in steps("People moving to Texas")[1:]]
    assert ranks == ["people_in", "people_out"]
    assert steps("Which states are people leaving?")[1][1]["lowest"]


def test_tax_return_questions():
    def arguments(question):
        topics = plan_query(question).topics
        topic = next(t for t in topics if t.label.startswith("Income and tax"))
        return [s.arguments for s in topic.steps]

    assert arguments("Which state pays the most income tax?")[1]["items"] == [
        "income_tax"
    ]
    rich = arguments("How many millionaires live in New York?")
    assert rich[1] == {"states": ["New York"], "by_income_class": True}


def test_wage_question_without_an_occupation_adds_none():
    assert not [i for i in planned_ids("How fast are wages growing?") if "OEU" in i]


def test_state_house_prices_are_not_called_national():
    guidance = " ".join(plan_query("House prices in Texas").guidance)
    assert "national" not in guidance


def test_disaster_steps_are_filled_in():
    plan = plan_query("How much aid did hurricanes bring to Florida in 2022?")
    totals, search = plan.topics[0].steps
    assert totals.arguments == {
        "states": ["Florida"],
        "start_year": 2022,
        "end_year": 2022,
        "incident_types": ["Hurricane", "Tropical Storm"],
        "group_by": ["year"],
    }
    assert search.arguments["order_by"] == "largest"
    ranking = plan_query("Which states got the most disaster aid?").topics[0].steps[0]
    assert ranking.arguments == {"group_by": ["state"]}


def test_unmatched_question_says_so():
    plan = plan_query("Who won the game?")
    assert not plan.topics and not plan.not_covered and plan.guidance


def test_plans_only_name_real_tools_and_series():
    for step in (step for topic in TOPICS for step in topic.steps):
        assert asyncio.run(mcp.get_tool(step.tool)) is not None
        assert all(map(describe, step.arguments.get("series_ids", [])))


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
        (
            "How many Ecuadorians did Border Patrol stop at the southwest border?",
            "dhs_get_border_encounters",
            {"citizenships": ["Ecuador"], "border": "southwest"},
        ),
        (
            "How many people crossed the Mexican border?",
            "dhs_get_border_encounters",
            {"border": "southwest"},
        ),
        (
            "Which classes of green card do people from Ecuador get?",
            "dhs_get_green_card_classes",
            {"countries": ["Ecuador"]},
        ),
        ("What is the Gini index?", "census_get_report_table", {"table": 6}),
    ],
)
def test_census_steps_are_filled_in(question, tool, arguments):
    assert steps(question)[tool] == arguments


def test_bank_steps_are_filled_in():
    found = steps("How many banks failed in Georgia from 2008 to 2010?")
    assert found["fdic_get_failures"] == {
        "state": "Georgia",
        "start_year": 2008,
        "end_year": 2010,
    }
    found = steps("Which banks have the most bank deposits in Texas?")
    assert found == {"fdic_get_local_deposits": {"state": "Texas"}}
    assert steps("How big are credit unions?") == {
        "ncua_get_credit_union_totals": {},
        "ncua_search_credit_unions": {},
    }


@pytest.mark.parametrize(
    "question, tool, arguments",
    [
        (
            "How much foreign aid did Ecuador get in 2024?",
            "usaspending_get_awards",
            {"country": "Ecuador", "start_year": 2024, "end_year": 2024},
        ),
        (
            "How much foreign aid did Ecuador get in 2024?",
            "usaspending_rank_awards",
            {"by": "agency", "country": "Ecuador", "fiscal_year": 2024},
        ),
        (
            "How many federal contracts did NASA award in Georgia?",
            "usaspending_get_awards",
            {"state": "Georgia", "agency": "NASA"},
        ),
        (
            "Which states get the most grants from the Education Department?",
            "usaspending_rank_awards",
            {"by": "state", "agency": "ED"},
        ),
        (
            "Which countries receive the most foreign aid?",
            "usaspending_rank_awards",
            {"by": "country"},
        ),
    ],
)
def test_awards_steps_are_filled_in(question, tool, arguments):
    assert steps(question)[tool] == arguments


def test_state_income_uses_the_acs_only():
    found = steps("What is the median income in Texas?")
    assert list(found) == ["census_get_acs"]
    assert asyncio.run(mcp.get_tool("census_get_acs")) is not None


def test_farm_plan_uses_the_places_of_the_question():
    steps = plan_query("What is net farm income in Iowa?").topics[0].steps
    assert steps[0].arguments["places"] == ["Iowa"]
    ranking = plan_query("Which states have the most food insecurity?").topics[0]
    assert ranking.steps[0].arguments == {"places": ["all states"]}
