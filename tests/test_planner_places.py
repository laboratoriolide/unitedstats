"""How a plan reads the places and years of a question."""

import asyncio
import contextlib

import httpx
import pytest

from benchmark.wide import QUESTIONS as WIDE
from unitedstats.bls import search
from unitedstats.census import questions
from unitedstats.planner.tools import plan_query
from unitedstats.server import mcp

DC = "District of Columbia"
NYC = "New York city, New York"
KANSAS_CITIES = ["Kansas City city, Missouri", "Kansas City city, Kansas"]
POVERTY = ["B17001_001", "B17001_002"]

# The question, a tool its plan must hold, and arguments that call must have. None
# means that the argument must be absent.
PLANNED = [
    ("Population of Washington, DC", "census_get_population", {"geographies": [DC]}),
    ("Median income in Washington, D.C.", "census_get_acs", {"geographies": [DC]}),
    ("Bank failures in Washington DC", "fdic_get_failures", {"state": DC}),
    ("Disasters in Washington, DC", "fema_get_disaster_totals", {"states": [DC]}),
    ("Tax returns in Washington, DC", "irs_get_state_income", {"states": [DC]}),
    ("Federal grants in Washington, DC", "usaspending_get_awards", {"state": DC}),
    (
        "What is the population of New York City?",
        "census_get_acs",
        {"variables": ["B01003_001"], "geographies": [NYC]},
    ),
    (
        "What is median household income in Kansas City?",
        "census_get_acs",
        {"variables": ["B19013_001"], "geographies": KANSAS_CITIES},
    ),
    (
        "What is the population of Virginia Beach?",
        "census_get_acs",
        {"geographies": ["Virginia Beach city, Virginia"]},
    ),
    ("Disasters in Oklahoma City", "fema_get_disaster_totals", {"states": None}),
    ("Bank failures in New York City", "fdic_get_failures", {"state": None}),
    ("Population of CA", "census_get_population", {"geographies": ["California"]}),
    ("FEMA aid in TX", "fema_get_disaster_totals", {"states": ["Texas"]}),
    (
        "Federal grants in Richmond, VA",
        "usaspending_get_awards",
        {"state": "Virginia", "agency": None},
    ),
    (
        "What did Georgia export to China in 2024?",
        "census_get_trade",
        {"partners": ["China"], "start_year": 2024, "end_year": 2024},
    ),
    (
        "How many green cards were given in Georgia in 2023?",
        "dhs_get_immigration",
        {"countries": None, "start_year": 2023, "end_year": 2023},
    ),
    (
        "How many immigrants from Georgia got a green card?",
        "dhs_get_immigration",
        {"countries": ["Total", "Georgia"]},
    ),
    (
        "US trade with Georgia since 2018",
        "census_get_trade",
        {"partners": ["Georgia"], "start_year": 2018, "end_year": None},
    ),
    (
        "US exports to China since 2018",
        "census_get_trade",
        {"start_year": 2018, "end_year": None},
    ),
    (
        "How has the population of Texas changed since 2020?",
        "census_get_population",
        {"geographies": ["Texas"], "years": [2020, 2026]},
    ),
    (
        "FEMA aid in Texas after 2017",
        "fema_get_disaster_totals",
        {"start_year": 2018, "end_year": None},
    ),
    (
        "Tax returns in Ohio from 2020",
        "irs_get_state_income",
        {"years": [2020, 2021, 2022, 2023]},
    ),
    (
        "How many banks failed before 1990?",
        "fdic_get_failures",
        {"start_year": 1934, "end_year": 1989},
    ),
    (
        "How many banks have failed since 2008?",
        "fdic_get_failures",
        {"start_year": 2008, "end_year": None},
    ),
    (
        "Federal contracts between 2015 and 2018",
        "usaspending_get_awards",
        {"start_year": 2015, "end_year": 2018},
    ),
    (
        "What is the population of the United States?",
        "census_get_population",
        {"geographies": ["United States"], "rank_by": None},
    ),
    (
        "What is the top tax return income in the United States?",
        "irs_get_state_income",
        {"states": ["US"], "rank_by": None},
    ),
    (
        "What are the most expensive disasters in the United States?",
        "fema_get_disaster_totals",
        {"group_by": ["year"]},
    ),
    (
        "What are the biggest federal contracts in the United States?",
        "usaspending_rank_awards",
        {"by": "agency"},
    ),
    (
        "What was the wettest month in the United States since 1990?",
        "noaa_get_climate",
        {"places": ["US"], "start_year": 1990, "end_year": None},
    ),
    ("Rainfall in Austin, TX", "noaa_get_climate", {"places": ["Texas"]}),
    (
        "Is the poverty rate in Harris County higher than in Dallas County?",
        "census_get_acs",
        {"variables": POVERTY, "geographies": ["Harris County", "Dallas County"]},
    ),
    (
        "Is poverty higher in Harris County or Dallas County, Texas?",
        "census_get_acs",
        {"geographies": ["Harris County, Texas", "Dallas County, Texas"]},
    ),
    (
        "How many people died of drug overdoses in West Virginia in 2024?",
        "cdc_get_state_death_rates",
        {
            "states": ["West Virginia"],
            "causes": ["Drug overdose"],
            "start": "2024-Q1",
            "end": "2024-Q4",
        },
    ),
    (
        "How many babies were born in Texas in 2023?",
        "cdc_get_birth_death_counts",
        {"states": ["Texas"], "start": "2023-01", "end": "2023-12"},
    ),
    (
        "Bank deposits in Harris County, Texas in 2020",
        "fdic_get_local_deposits",
        {"state": "Texas", "county": "Harris County", "year": 2020},
    ),
    (
        "What was farm income in Iowa since 2015?",
        "ers_get_farm_finances",
        {"places": ["Iowa"], "start_year": 2015, "end_year": None},
    ),
    (
        "¿Cuántas personas viven en la ciudad de Nueva York? Dime la población",
        "census_get_acs",
        {"geographies": [NYC]},
    ),
    # Names that must stay a state.
    (
        "Population of New York state",
        "census_get_population",
        {"geographies": ["New York"]},
    ),
    (
        "Population of Washington state",
        "census_get_population",
        {"geographies": ["Washington"]},
    ),
    ("Population of Kansas", "census_get_population", {"geographies": ["Kansas"]}),
    ("Population of Virginia", "census_get_population", {"geographies": ["Virginia"]}),
    (
        "How did the population of Texas change from 2020 to 2023?",
        "census_get_population",
        {"geographies": ["Texas"], "years": [2020, 2023]},
    ),
]


@pytest.mark.parametrize("question, tool, arguments", PLANNED)
def test_planned_call(question, tool, arguments):
    steps = [s for topic in plan_query(question).topics for s in topic.steps]
    call = next(s.arguments for s in steps if s.tool == tool)
    assert {name: call.get(name) for name in arguments} == arguments


@pytest.mark.parametrize(
    "question, note",
    [
        ("Disasters in Oklahoma City", "not for Oklahoma City"),
        ("Federal grants in Richmond, VA", "not for Richmond, Virginia"),
        ("House prices in Cook County, Illinois", "not for Cook County, Illinois"),
        ("What did Georgia export to China?", "names Georgia, but"),
        ("Green cards in Georgia in 2023", "names Georgia, but"),
        ("What is the unemployment rate in Canada?", "not for Canada"),
        ("What is the population of Canada?", "not for Canada"),
        ("Unemployment rate for Black Americans", "lists none of them"),
        ("How many manufacturing jobs are there?", "an industry (manufacturing)"),
        ("Population of Texas in 2010", "nothing for 2010"),
        ("Tax returns in Ohio since 2010", "nothing for 2010 to 2013"),
        ("US exports to China since 1980", "nothing for 1980 to 1984"),
        ("Federal contracts since 2001", "nothing for 2001 to 2007"),
        ("Bank failures since 1930", "nothing for 1930 to 1933"),
        ("What was the Gini index in 1990?", "do not hold the years"),
        ("Which county has the most uninsured?", "counties one state at a time"),
        ("Show me poverty by county", "lists the first ten"),
        ("Which county in Texas has the most uninsured?", "figures per call"),
        ("Poverty in Harris County", "does not say the state of Harris County"),
        ("How many people died of an overdose?", "no count for Drug overdose"),
    ],
)
def test_guidance_says_what_the_steps_do_not_give(question, note):
    assert note in " ".join(plan_query(question).guidance)


@pytest.mark.parametrize(
    "question",
    [
        "What is the population of Texas?",
        "US exports to China since 2018",
        "How much foreign aid did Ecuador get in 2024?",
        "What is the unemployment rate in CA?",
        "How many covid deaths were there in Ohio in 2024?",
        "How much do construction workers earn?",
        "Unemployment insurance and the unemployment rate",
    ],
)
def test_no_note_when_the_steps_give_it_all(question):
    # Beside the general advice, which starts the same way in every plan.
    general = ("Run the steps", "Before replying", "After giving", "Each BLS call")
    assert [g for g in plan_query(question).guidance if not g.startswith(general)] == []


def test_series_search_says_it_has_no_cities():
    found = search.find("unemployment rate in Austin, TX")
    assert "None of these is for Austin, Texas" in " ".join(found.notes)


def test_cdc_comes_before_census_for_deaths_and_births():
    for question in ("How many deaths were there in the US in 2025?", "Births in Ohio"):
        first, *others = plan_query(question).topics
        assert first.steps[0].tool.startswith("cdc_")
        assert "Population and origin" in [topic.label for topic in others]


def test_poverty_rates_are_compared_with_a_test():
    plan = plan_query("Is the poverty rate higher in Texas or in Ohio?")
    assert plan.topics[0].steps[-1].tool == "calc_difference_test"
    assert not plan.not_covered


@pytest.mark.parametrize(
    "text, first, last, unit",
    [
        ("at the end of June 2026", "2026-06-01", "2026-06-30", "month"),
        ("between March and June 2025", "2025-03-01", "2025-06-30", "month"),
        ("from June 2025 to 2026", "2025-06-01", "2026-12-31", "month"),
        ("since Sept. 2024", "2024-09-01", None, "month"),
        ("before June 2020", None, "2020-06-30", "month"),
        ("on December 16, 2026", "2026-12-16", "2026-12-16", "day"),
        ("on 16 December 2026", "2026-12-16", "2026-12-16", "day"),
        ("on 2026-12-16", "2026-12-16", "2026-12-16", "day"),
        ("in the third quarter of 2026", "2026-07-01", "2026-09-30", "quarter"),
        ("in Q3 2026", "2026-07-01", "2026-09-30", "quarter"),
        ("in 2026Q3", "2026-07-01", "2026-09-30", "quarter"),
        ("in the first half of 2025", "2025-01-01", "2025-06-30", "month"),
        # It is another quarter of the calendar.
        ("third quarter of fiscal 2026", "2026-01-01", "2026-12-31", "year"),
        ("on February 30, 2024", "2024-01-01", "2024-12-31", "year"),
        ("in 2024", "2024-01-01", "2024-12-31", "year"),
    ],
)
def test_dates(text, first, last, unit):
    found = questions.dates(text)
    assert found is not None and found.unit == unit
    ends = [None if day is None else f"{day}" for day in (found.first, found.last)]
    assert ends == [first, last]


def test_months_are_counted_in_the_fiscal_year_they_are_in():
    read = questions.in_fiscal_years
    assert read("in October 2025") == "in 2026"
    assert read("in September 2025") == "in 2025"
    assert read("from June 2025 to June 2026") == "from 2025 to 2026"
    assert read("in fiscal 2025") == "in fiscal 2025"


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Is it OK to compare CA and TX?", ["California", "Texas"]),
        ("jobs IN construction, OR hiring, HI", []),
        ("Tell ME about jobs in OR", ["Oregon"]),
        ("IS IT GOOD TO WORK IN ME", []),
        ("jobs in ca", []),
        ("What does the VA spend?", []),
        ("OR and WA", ["Washington", "Oregon"]),
        ("Washington, DC, Maryland and Virginia", [DC, "Maryland", "Virginia"]),
        ("Washington County", []),
        ("Which Texas county grew the most?", ["Texas"]),
        ("New York City", []),
        ("the New York Fed", []),
        ("Ohio, Texas and Iowa", ["Texas", "Iowa", "Ohio"]),
        ("new york state", ["New York"]),
    ],
)
def test_states(text, expected):
    assert questions.states(text) == expected


@pytest.mark.parametrize(
    "text, first, last, listed",
    [
        ("since 2018", 2018, None, ()),
        ("after 2018", 2019, None, ()),
        ("after March 2018", 2018, None, ()),
        ("from January 2018", 2018, None, ()),
        ("since the 1990s", 1990, None, ()),
        ("from 2018 to 2020", 2018, 2020, ()),
        ("between 2018 and 2020", 2018, 2020, ()),
        ("2018-2020", 2018, 2020, ()),
        ("in the 1980s", 1980, 1989, ()),
        ("before 2018", None, 2017, ()),
        ("until 2018", None, 2018, ()),
        ("in 2018 and 2020", 2018, 2020, (2018, 2020)),
        ("in 2018", 2018, 2018, (2018,)),
    ],
)
def test_period(text, first, last, listed):
    assert questions.period(text) == (first, last, listed)


@pytest.mark.parametrize(
    "text, places",
    [
        ("Harris and Dallas counties, Texas", ["Harris", "Dallas"]),
        ("In Texas, do Harris and Dallas counties differ?", ["Harris", "Dallas"]),
        ("Compare Harris County, Dallas County and Bexar County, TX",
         ["Harris", "Dallas", "Bexar"]),
        ("Harris, Dallas, and Bexar Counties in Texas", ["Harris", "Dallas", "Bexar"]),
    ],
)  # fmt: skip
def test_counties_that_share_a_state(text, places):
    assert questions.counties(text) == [f"{name} County, Texas" for name in places]
    assert questions.cities(text) == []


@pytest.mark.parametrize(
    "text, places",
    [
        ("Multnomah, Washington and Clackamas counties, Oregon",
         ["Multnomah County, Oregon", "Washington County, Oregon",
          "Clackamas County, Oregon"]),
        ("Orleans and Jefferson parishes, LA",
         ["Orleans Parish, Louisiana", "Jefferson Parish, Louisiana"]),
        ("Compare Texas and Ohio counties",
         ["all counties in Texas", "all counties in Ohio"]),
        ("Which counties in Texas are poorest?", ["all counties in Texas"]),
        ("poverty by county", []),
        ("poverty by state", ["all states"]),
        ("Is Mississippi the poorest state?", ["all states"]),
        ("the states of Texas and Ohio", ["Texas", "Ohio"]),
        ("Austin, TX", ["Austin city, Texas"]),
        ("across the United States", []),
    ],
)  # fmt: skip
def test_places_for_the_survey(text, places):
    assert questions.survey_places(text) == places


class Sent(BaseException):
    """The tool accepted its arguments and went on to the network."""


# The newest years come from copies, so a planned call may download nothing.
COPIED = {"cdc_get_life_expectancy", "cdc_get_state_life_expectancy"}


def assert_accepted(asked, monkeypatch):
    async def send(*_, **__):
        raise Sent

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    steps = {
        (step.tool, str(step.arguments)): step
        for question in asked
        for topic in plan_query(question).topics
        for step in topic.steps
        # Its numbers are the results of the step before.
        if step.tool != "calc_difference_test"
    }

    async def run():
        for step in steps.values():
            tool = await mcp.get_tool(step.tool)
            if step.tool in COPIED:
                with contextlib.suppress(Sent):
                    await tool.run(step.arguments)
                continue
            with pytest.raises(BaseException) as caught:
                await tool.run(step.arguments)
            assert "Sent" in repr(caught.value), (step, caught.value)

    asyncio.run(run())


def test_every_planned_call_is_accepted(monkeypatch):
    asked = [*(question for question, *_ in PLANNED), *(q.text for q in WIDE)]
    assert_accepted(asked, monkeypatch)


def test_house_prices_of_a_city_start_from_its_metro():
    [topic] = plan_query("House prices in Austin since 2020").topics
    assert topic.steps[0].arguments["places"] == ["Austin"]
