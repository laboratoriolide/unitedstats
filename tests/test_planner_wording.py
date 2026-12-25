"""Needs asked in several everyday wordings, in English and Spanish, and their dates."""

import re

import pytest

from benchmark.questions import QUESTIONS
from tests.test_planner_places import assert_accepted
from unitedstats import server
from unitedstats.planner import topics
from unitedstats.planner.everyday import plain
from unitedstats.planner.tools import plan_query

CORE = ["CUSR0000SA0L1E", "CUUR0000SA0L1E"]
ECI = ["CIS1010000000000I", "CIU1010000000000I"]
CARD_RATES = "RIFSPBCICC_N.M"
DC = "District of Columbia"
BUDGET = "Federal budget: receipts, spending and the deficit"

# A tool, arguments its call must have (None: must not have), and the ways to ask.
ASKED = [
    # What the people of a place are called.
    (
        "irs_get_migration_flows",
        {"state": "New York", "other_states": ["Florida"]},
        [
            "How many New Yorkers moved to Florida?",
            "¿Cuántos neoyorquinos se mudaron a Florida?",
        ],
    ),
    (
        "dhs_get_immigration",
        {"measure": "naturalizations", "countries": ["Total", "Colombia"]},
        [
            "How many Colombians became Americans?",
            "¿Cuántos colombianos se hicieron estadounidenses?",
        ],
    ),
    (
        "census_get_population",
        {},
        ["How many Californians are there?", "¿Cuántos californianos hay?"],
    ),
    (
        "census_get_small_areas",
        {"geographies": ["Mississippi"], "measures": ["child_poverty_rate"]},
        ["What share of kids in Mississippi are poor?"],
    ),
    ("fdic_search_banks", {"name": "Wells Fargo"}, ["How big is Wells Fargo?"]),
    (
        "fdic_get_local_deposits",
        {"state": "Texas", "county": "Dallas County"},
        ["Which banks dominate in Dallas County, Texas?"],
    ),
    (
        "census_get_trade",
        {"partners": ["Ecuador"]},
        ["¿Cuánto le vende Estados Unidos a Ecuador?"],
    ),
    # The same facts, asked with a verb.
    (
        "fdic_get_failures",
        {},
        [
            "Did any banks fail in 2025?",
            "Have any US banks collapsed this year?",
            "Which banks went under in 2023?",
            "How many times has a bank failed since 2010?",
            "¿Fallaron bancos en 2025?",
        ],
    ),
    ("fdic_get_local_deposits", {}, ["Did any bank close branches in Texas?"]),
    ("bls_get_series", {}, ["Did prices rise last month?"]),
    (
        "bls_get_series",
        {"series_ids": ["CUSR0000SEHA", "CUUR0000SEHA"]},
        ["How much have rents gone up this year?", "¿Cuánto subió el alquiler?"],
    ),
    ("treasury_get_budget", {}, ["How much money do import duties bring in?"]),
    (
        "dhs_get_border_encounters",
        {"citizenships": ["Venezuela"]},
        ["How many Venezuelans were encountered at the border in 2023?"],
    ),
    ("treasury_get_debt", {}, ["How much do we owe?"]),
    ("frb_get_series", {}, ["Are factories producing more?"]),
    ("census_get_trade", {}, ["Do we buy more from China than Vietnam?"]),
    (
        "census_get_indicators",
        {},
        ["Did shoppers spend more in November 2026?", "Are builders starting homes?"],
    ),
    ("census_get_report_table", {}, ["Are many children poor?"]),
    # Months, quarters and days reach the arguments.
    (
        "treasury_get_debt",
        {"frequency": "month_end", "start": "2026-06", "end": "2026-06"},
        [
            "How big was the national debt at the end of June 2026?",
            "National debt in June 2026",
            "¿Cuál era la deuda nacional a finales de junio de 2026?",
        ],
    ),
    (
        "treasury_get_debt",
        {"frequency": None, "start": "2024-12-27", "end": "2025-01-01"},
        ["What was the national debt on January 1, 2025?"],
    ),
    (
        "treasury_get_debt",
        {"frequency": "fiscal_year", "start": "2020", "end": "2020"},
        ["What was the national debt in 2020?"],
    ),
    (
        "treasury_get_budget",
        {"frequency": "month", "start": "2026-11", "end": "2026-11"},
        [
            "What was the budget deficit in November 2026?",
            "¿Cuál fue el déficit fiscal en noviembre de 2026?",
        ],
    ),
    (
        "nyfed_get_rates",
        {"start_date": "2026-12-16", "end_date": "2026-12-16"},
        [
            "What was the effective federal funds rate on December 16, 2026?",
            "SOFR on 16 December 2026",
            "¿Cuál fue la tasa de fondos federales el 16 de diciembre de 2026?",
        ],
    ),
    (
        "nyfed_get_target_changes",
        {"start_date": "2022-01-01", "end_date": "2022-12-31"},
        [
            "How many times did the Fed raise rates in 2022?",
            "¿Cuántas veces subió las tasas la Fed en 2022?",
        ],
    ),
    # A year of daily rates is too long an answer.
    (
        "nyfed_get_rates",
        {"start_date": "2022-12-24", "end_date": "2022-12-31"},
        ["What was the federal funds rate in 2022?"],
    ),
    (
        "dhs_get_border_encounters",
        {
            "citizenships": ["Total"],
            "border": "southwest",
            "frequency": "month",
            "start_fiscal_year": 2023,
        },
        [
            "How many migrants were stopped at the southwest border in September 2023?",
            "Southern border crossings in March 2023",
            "¿Cuántos encuentros hubo en la frontera sur en septiembre de 2023?",
        ],
    ),
    (
        "dhs_get_border_encounters",
        {"frequency": "month", "start_fiscal_year": 2025},
        ["How many border encounters were there in October 2024?"],
    ),
    (
        "fdic_get_industry",
        {"frequency": None, "start": "2026-Q3", "end": "2026-Q3"},
        [
            "How much money did US banks make in the third quarter of 2026?",
            "What was the net income of banks in Q3 2026?",
            "¿Cuánto dinero ganaron los bancos en el tercer trimestre de 2026?",
        ],
    ),
    (
        "fhfa_rank_house_prices",
        {"period": "2026-Q3"},
        [
            "Which state had the fastest rising home prices in the third quarter of 2026?",
            "Where did house prices rise the most in 2026-Q3?",
        ],
    ),
    (
        "cdc_get_deaths",
        {
            "states": ["Ohio"],
            "frequency": "month",
            "start": "2025-03",
            "end": "2025-03",
        },
        ["How many people died in Ohio in March 2025?"],
    ),
    (
        "cdc_get_infant_maternal_mortality",
        {"start": "2022-01", "end": "2022-12"},
        ["What was infant mortality in 2022?"],
    ),
    (
        "census_get_trade",
        {"partners": ["China"], "frequency": "monthly", "start_year": 2026},
        ["US imports from China in September 2026"],
    ),
    (
        "ers_get_food_prices",
        {"start_year": 2022, "end_year": 2022},
        ["How much did food prices rise in 2022?"],
    ),
    # A change needs the year before too.
    (
        "bls_get_series",
        {"start_year": 2025, "end_year": 2026},
        [
            "How many jobs did the US economy lose in November 2026?",
            "What was unemployment in the second quarter of 2026?",
            "¿Cuál fue la inflación en junio de 2026?",
        ],
    ),
    (
        "frb_get_series",
        {"start_year": 2023, "end_year": 2024},
        ["How much credit card debt was there in May 2024?"],
    ),
    # Series that hold the figure asked for.
    (
        "treasury_get_budget_breakdown",
        {"months": ["2026-09"], "categories": ["Customs Duties"]},
        [
            "How much did the government collect in tariffs in fiscal 2026?",
            "How much money did tariffs bring in in 2026?",
            "What was the revenue from tariffs in 2026?",
            "¿Cuánto recaudó el gobierno en aranceles en el año fiscal 2026?",
        ],
    ),
    (
        "cdc_get_birth_rates",
        {"topics": ["Teen Birth Rates"]},
        [
            "How many babies are born to teenagers in the US?",
            "What is the teen birth rate?",
            "¿Cuántos bebés nacen de madres adolescentes?",
        ],
    ),
    (
        "dhs_get_immigration",
        {"countries": ["Total", "Mexico"], "start_year": 2023, "end_year": 2023},
        [
            "How many people got green cards in fiscal 2023, and how many from Mexico?",
            "What share of green cards went to Mexicans in 2023?",
        ],
    ),
    # Every state, to know which one leads.
    (
        "census_get_acs",
        {"variables": ["B19013_001"], "geographies": ["all states"]},
        [
            "Is Mississippi the poorest state by household income?",
            "Which state has the highest median household income?",
            "What is the state with the lowest median income?",
            "¿Es Mississippi el estado más pobre?",
        ],
    ),
    (
        "census_get_small_areas",
        {"geographies": ["all counties in Texas"], "rank_by": "poverty_rate"},
        ["Which county in Texas has the highest poverty rate?"],
    ),
    (
        "irs_get_state_migration",
        {"states": ["Hawaii"], "years": [2022]},
        [
            "How many people left Hawaii for other states between 2021 and 2022?",
            "How many taxpayers moved out of Hawaii in 2022?",
        ],
    ),
    # Topics found by natural wording.
    (
        "census_get_population",
        {"geographies": ["all states"], "rank_by": "change", "years": None},
        [
            "Which state gained the most people last year?",
            "Which states are adding the most residents?",
            "¿Qué estado ganó más personas el año pasado?",
        ],
    ),
    (
        "census_get_population",
        {"geographies": ["United States"], "years": [2026]},
        [
            "Did more people move to the US than leave it in 2026?",
            "How many people left the country in 2026?",
            "What was net international migration in 2026?",
            "¿Se mudaron más personas a Estados Unidos en 2026?",
        ],
    ),
    (
        "fhfa_rank_house_prices",
        {"order": "lowest", "limit": 51},
        [
            "Are homes getting cheaper in Washington, DC?",
            "Is housing cheaper in Texas now?",
            "¿Se están abaratando las casas en Washington, DC?",
        ],
    ),
    (
        "fhfa_get_house_prices",
        {"places": ["Idaho"]},
        [
            "Is it getting more expensive to buy a house in Idaho?",
            "How much do homes cost in Idaho?",
            "¿Están más caras las casas en Idaho?",
        ],
    ),
    (
        "cdc_get_leading_causes",
        {"start": "2017", "end": "2017"},
        [
            "What killed the most Americans in 2017?",
            "What was the leading cause of death in 2017?",
            "What was the biggest killer in 2017?",
            "¿Qué mató a más estadounidenses en 2017?",
        ],
    ),
    (
        "dhs_get_immigration",
        {"measure": "naturalizations", "start_year": 2024, "end_year": 2024},
        [
            "How many people became US citizens in fiscal year 2024?",
            "How many immigrants were sworn in as citizens in 2024?",
            "¿Cuántas personas se hicieron ciudadanos estadounidenses en 2024?",
        ],
    ),
    (
        "dhs_get_immigration",
        {"measure": "naturalizations", "start_year": None},
        ["How many people became US citizens last year?"],
    ),
    (
        "irs_get_state_income",
        {"states": ["US"], "years": [2023]},
        [
            "How much income did Americans report on their taxes for 2023?",
            "How many people filed taxes in 2023?",
            "¿Cuánto ingreso declararon los estadounidenses en sus impuestos de 2023?",
        ],
    ),
    (
        "irs_get_migration_flows",
        {"state": "California", "other_states": ["Texas"], "years": [2022]},
        [
            "How many taxpayers left California for Texas in 2022?",
            "How many people moved from California to Texas in 2022?",
            "¿Cuántos contribuyentes dejaron California por Texas en 2022?",
        ],
    ),
    (
        "noaa_get_climate",
        {"places": ["US"], "span": "year", "start_year": 2024, "end_year": 2024},
        [
            "How hot was 2024 in the United States?",
            "Was 2024 warmer than usual?",
            "¿Cuánto calor hizo en 2024?",
        ],
    ),
    (
        "noaa_get_climate",
        {"start_year": 1895, "end_year": None},
        [
            "What was the hottest year on record in the United States?",
            "What was the driest year ever in Texas?",
        ],
    ),
    (
        "ers_get_food_security",
        {"start_year": None},
        [
            "How many American households struggle to afford food?",
            "How many families can't afford groceries?",
            "How many kids don't have enough to eat?",
            "¿Cuántos hogares no pueden pagar la comida?",
        ],
    ),
    (
        "usaspending_get_awards",
        {"agency": "DOD", "start_year": 2025, "end_year": 2025},
        [
            "How much did the Pentagon award in contracts in 2025?",
            "What did the Defense Department spend on contracts in 2025?",
            "¿Cuánto otorgó el Pentágono en contratos en 2025?",
        ],
    ),
    (
        "usaspending_get_awards",
        {"agency": "NASA", "frequency": "month", "start_year": 2026},
        ["How much did NASA spend on contracts in October 2025?"],
    ),
    (
        "usaspending_get_awards",
        {"country": "Ukraine"},
        [
            "How much aid does the US give to Ukraine?",
            "How much money has the US sent to Ukraine?",
            "¿Cuánta ayuda da Estados Unidos a Ucrania?",
        ],
    ),
    (
        "treasury_get_interest_expense",
        {"start": None},
        [
            "How much does the government pay in interest?",
            "How much does the US pay in interest on its debt?",
        ],
    ),
    # ACS facts are searched with a few words, not with the whole question.
    (
        "census_search_acs",
        {"query": "educational attainment bachelor's degree"},
        [
            "What share of adults in Texas have a college degree?",
            "How many people have a bachelor's degree?",
            "¿Cuántas personas tienen título universitario en Texas?",
        ],
    ),
    # The official report for the nation, and the survey for places.
    (
        "census_get_report_table",
        {"report": "health_insurance", "table": 6},
        [
            "What percent of Americans are uninsured?",
            "¿Cuántos estadounidenses no tienen seguro de salud?",
        ],
    ),
    (
        "calc_acs_total",
        {"of_variables": ["B27010_001"], "geographies": ["Florida"], "year": None},
        [
            "How many people have no health insurance in Florida?",
            "How many uninsured people are there in Florida?",
            "¿Cuántas personas no tienen seguro de salud en Florida?",
        ],
    ),
    (
        "census_search_acs",
        {"query": "median gross rent"},
        [
            "What is the median rent in Austin, Texas?",
            "How much do renters pay in Ohio?",
            "¿Cuál es el alquiler mediano en California?",
        ],
    ),
    (
        "census_get_acs",
        {"variables": ["B25003_001", "B25003_002"], "years": [2024]},
        [
            "What was the home ownership rate in Ohio in 2024?",
            "How many families owned their home in 2024?",
            "¿Cuántas familias tenían casa propia en 2024?",
        ],
    ),
    (
        "census_get_indicators",
        {"start_year": 2023, "end_year": 2024},
        [
            "How many families owned their home in 2024?",
            "How much did retail sales grow in 2024?",
            "¿Cuántas viviendas iniciadas hubo en 2024?",
        ],
    ),
    # Yields by day, month or year, of the maturity in the question.
    (
        "frb_get_series",
        {"series_names": ["RIFLGFCY10_N.M"], "start_year": 2026, "end_year": 2026},
        [
            "What was the 10-year Treasury yield in June 2026?",
            "¿Cuál fue el rendimiento del bono del Tesoro a 10 años en junio de 2026?",
        ],
    ),
    (
        "frb_get_series",
        {"series_names": ["RIFLGFCY02_N.B"], "start_year": None, "latest": 5},
        ["What does a two-year note yield?", "2-year Treasury yield"],
    ),
    (
        "frb_get_series",
        {"series_names": ["RIFLGFCY30_N.B"], "start_year": 2026, "end_year": 2026},
        ["What was the 30-year Treasury yield on December 16, 2026?"],
    ),
    (
        "frb_get_series",
        {"series_names": ["RIFLGFCY10_N.A"], "start_year": 2020, "end_year": 2022},
        ["10-year Treasury yield between 2020 and 2022"],
    ),
    # Amounts per person and in constant dollars, for the dates asked for.
    (
        "calc_per_person",
        {"series_id": "debt/total", "periods": ["2026-06"]},
        ["What was the national debt per person in June 2026?"],
    ),
    (
        "calc_real_values",
        {"periods": ["2019", "latest"]},
        ["real wages since 2019", "¿Han subido los sueldos reales desde 2019?"],
    ),
    (
        "calc_real_values",
        {"periods": ["2020", "2024"]},
        ["Did real wages rise between 2020 and 2024?"],
    ),
    (
        "census_search_acs",
        {"query": "foreign born Mexico"},
        [
            "How many people born in Mexico live in the US?",
            "How many immigrants from Mexico live in Texas?",
            "¿Cuántas personas nacidas en México viven en Estados Unidos?",
        ],
    ),
    (
        "census_search_acs",
        {"query": "italian ancestry"},
        ["How many people of Italian ancestry live in New Jersey?"],
    ),
]
CASES = [(tool, wanted, q) for tool, wanted, asked in ASKED for q in asked]


def steps(question):
    return [s for topic in plan_query(question).topics for s in topic.steps]


@pytest.mark.parametrize("tool, wanted, question", CASES)
def test_planned_call(tool, wanted, question):
    calls = [s.arguments for s in steps(question) if s.tool == tool]
    assert wanted in [{name: call.get(name) for name in wanted} for call in calls]


# Beside those of CASES, in the topics whose calls depend most on the question.
OTHERS = """
poverty rate in 2024
What was the poverty rate in 1965?
What is the poverty line in 2025?
Child poverty in Mississippi
How has child poverty changed since 2019?
What was the supplemental poverty rate in Texas?
Compare the uninsured rate in Texas and Florida in 2023
Uninsured rate since 2010
homeownership rate in Austin, Texas
Do more people own homes in Iowa or Ohio?
construction spending since 2020
prime rate and 10-year Treasury yield in 2025
discount rate since 2022
Real 10-year yield
commercial paper rates
when is the next jobs report
debt per person
deficit per capita since 2021
Did wages beat inflation in 2025?
Were real wages higher in June 2026 than in 2019?
How many poor people do Texas and Ohio add up to?
""".strip().splitlines()


def test_every_planned_call_is_accepted(monkeypatch):
    assert_accepted([*OTHERS, *(question for *_, question in CASES)], monkeypatch)


def test_places_are_compared_with_a_test_and_one_place_is_not():
    for asked in ("poverty", "the uninsured rate", "the homeownership rate"):
        both = steps(f"Is {asked} higher in Texas than in Ohio?")
        assert both[-1].tool == "calc_difference_test"
        assert "calc_acs_total" in both[0].purpose
        alone = steps(f"What is {asked} in Texas?")
        assert "calc_difference_test" not in [s.tool for s in alone]


@pytest.mark.parametrize(
    "question, periods",
    [
        ("Did wages beat inflation in 2025?", ["2024", "2025"]),
        ("Were real wages higher in June 2026 than in 2019?", ["2019-06", "2026-06"]),
        ("Real wages from January 2020 to June 2026", ["2020-01", "2026-06"]),
    ],
)
def test_periods_of_real_wages(question, periods):
    assert steps(question)[0].arguments["periods"] == periods


def test_report_history_of_children_is_not_given_for_them():
    plan = plan_query("How has child poverty changed since 2019?")
    assert "for all ages" in " ".join(plan.guidance)


@pytest.mark.parametrize(
    "series, asked",
    [
        (CORE, ["What was core inflation over the past year?", "core CPI"]),
        (["WPUFD4"], ["How much did producer prices rise over the past year?"]),
        (
            ECI,
            [
                "How much did employers' labor costs rise in the year to September 2026?",
                "What was the employment cost index in the second quarter of 2026?",
                "¿Cuánto subieron los costos laborales en 2026?",
            ],
        ),
        ([CARD_RATES], ["What is the average credit card interest rate?"]),
        (
            ["OEUS360000000000029114113"],
            [
                "What do nurses make in New York?",
                "How much money does a nurse make in New York?",
                "¿Cuánto ganan las enfermeras en Nueva York?",
            ],
        ),
    ],
)
def test_planned_series(series, asked):
    for question in asked:
        names = [
            name
            for step in steps(question)
            for key in ("series_ids", "series_names")
            for name in step.arguments.get(key, [])
        ]
        assert set(series) <= set(names), question


@pytest.mark.parametrize(
    "tool, arguments, asked",
    [
        (
            "cdc_get_life_expectancy",
            {},
            [
                "How long do Americans live on average?",
                "How long can a woman expect to live?",
                "What is the average lifespan in the US?",
                "How old do Americans get on average?",
                "¿Cuántos años viven los estadounidenses?",
            ],
        ),
        (
            "cdc_get_life_expectancy",
            {"start": "1950", "end": "1950"},
            ["What was life expectancy in 1950?"],
        ),
        (
            "cdc_get_state_life_expectancy",
            {},
            [
                "Which state has the highest life expectancy?",
                "Life expectancy by state",
                "¿Qué estado tiene la mayor esperanza de vida?",
            ],
        ),
        (
            "cdc_get_state_life_expectancy",
            {"states": ["Texas"], "start": "2022", "end": "2022"},
            ["What was life expectancy in Texas in 2022?"],
        ),
        (
            "cdc_get_state_life_expectancy",
            {"states": ["Ohio"], "sexes": ["Both sexes", "Male", "Female"]},
            ["How long do women live in Ohio?"],
        ),
    ],
)
def test_life_expectancy(tool, arguments, asked):
    for question in asked:
        plan = plan_query(question)
        assert not plan.not_covered, question
        assert [t.label for t in plan.topics] == ["Life expectancy"], question
        first = steps(question)[0]
        assert (first.tool, first.arguments) == (tool, arguments), question


@pytest.mark.parametrize(
    "label, asked",
    [
        (
            "GDP",
            [
                "How fast did the US economy grow last quarter?",
                "Did the economy shrink in 2026?",
                "How big is the US economy?",
            ],
        ),
        (
            "Weekly claims",
            [
                "How many people filed for unemployment last week?",
                "What are weekly jobless claims?",
                "How many people get unemployment benefits?",
            ],
        ),
        (
            "Deaths in traffic crashes",
            [
                "How many traffic deaths were there in 2024?",
                "How many people died in car crashes last year?",
                "How many people were killed on the roads in Texas?",
            ],
        ),
    ],
)
def test_only_the_gap_is_named(label, asked):
    """No topic either, whose figure would pass for the one that is missing."""
    for question in asked:
        plan = plan_query(question)
        assert [gap.label.startswith(label) for gap in plan.not_covered] == [True]
        assert plan.topics == [], question


@pytest.mark.parametrize(
    "question, tool",
    [
        ("How many people born in Mexico live in the US?", "cdc_"),
        ("What is the interest rate on a 30-year mortgage?", "nyfed_"),
        ("How much does the US pay in interest on its debt?", "bls_"),
        ("Did more people move to the US than leave it in 2026?", "irs_"),
        ("How many people left their jobs in Texas?", "irs_"),
        ("How many taxpayers left California in 2022?", "irs_get_state_income"),
        ("Will tariffs raise prices?", "treasury_"),
        ("How many cars were made in 2025?", "bls_"),
    ],
)
def test_words_that_mean_something_else(question, tool):
    assert not [s.tool for s in steps(question) if s.tool.startswith(tool)]


def test_tariff_revenue_is_not_a_missing_tariff_rate():
    assert not plan_query("How much do tariffs bring in?").not_covered
    assert plan_query("What is the tariff on steel?").not_covered


def test_a_comparison_of_states_uses_the_year_asked_for():
    past = steps("Which state had the highest unemployment rate in 2020?")
    by_state = [s for s in past if "LASST" in str(s.arguments)]
    assert {s.tool for s in by_state} == {"bls_get_series"}
    assert {s.arguments["start_year"] for s in by_state} == {2020}
    plan = plan_query("Which state had the highest unemployment rate in May 2026?")
    assert "gives the newest figure only" in " ".join(plan.guidance)


def test_bls_years_stay_within_one_call():
    plan = plan_query("How has unemployment changed between 1990 and 2020?")
    years = plan.topics[0].steps[0].arguments
    assert (years["start_year"], years["end_year"]) == (2011, 2020)
    assert "Repeat them for the years before" in " ".join(plan.guidance)


def test_wages_of_an_occupation_are_for_the_latest_year():
    plan = plan_query("What did nurses earn in 2020?")
    wages = plan.topics[0].steps[-1]
    assert "start_year" not in wages.arguments
    assert "for the latest year only" in " ".join(plan.guidance)


def test_a_fiscal_year_that_is_not_over(monkeypatch):
    monkeypatch.setattr(topics, "today", lambda: topics.date(2026, 7, 1))
    step = steps("How much did tariffs bring in in 2026?")[0]
    assert "months" not in step.arguments
    plan = plan_query("How much did tariffs bring in in 2026?")
    assert "Fiscal 2026 is not over" in " ".join(plan.guidance)
    step = steps("How much do tariffs bring in?")[0]
    assert step.arguments["months"] == ["2025-09"]


def test_the_places_of_an_acs_search_are_for_the_next_call():
    plan = plan_query("What is the median rent in Austin, Texas in 2024?")
    purpose = plan.topics[0].steps[0].purpose
    assert "Austin city, Texas" in purpose and "2024" in purpose
    assert "national" not in " ".join(plan.guidance)


def test_the_significance_test_says_where_its_numbers_come_from():
    test = steps("Is the poverty rate higher in Texas or in Ohio?")[-1]
    assert test.tool == "calc_difference_test" and not test.arguments
    assert "from the step before" in test.purpose and "first_estimate" in test.purpose


def test_the_target_is_not_called_the_current_one():
    plan = plan_query("When did the Fed last cut rates?")
    purposes = " ".join(s.purpose for s in plan.topics[0].steps)
    assert "target now" not in purposes and "covers_to" in purposes
    assert "two days after" in " ".join(plan.topics[0].caveats)


def test_no_search_uses_the_whole_question():
    asked = [question for *_, question in CASES] + [q.text for q in QUESTIONS]
    for question in asked:
        for step in steps(question):
            if step.tool == "census_search_acs":
                assert len(re.findall(r"\w+", step.arguments["query"])) <= 6


@pytest.mark.parametrize(
    "question, labels",
    [
        ("How much do we owe on student loans?", ["Consumer credit"]),
        ("Did house prices rise in Texas?", ["House prices"]),
        ("Did food prices rise?", ["Food prices"]),
        ("What do factory workers make?", ["Wages and hours"]),
        (
            "How much did uninsured depositors lose when banks failed?",
            ["Bank failures"],
        ),
        ("Do poor states get more aid?", []),
        ("How much money do import duties bring in?", [BUDGET]),
        ("How many Venezuelans were stopped at the border?", ["Border encounters"]),
        ("How many Venezuelans live in Florida?", ["Population and origin"]),
        ("How much do we import from China?", ["Trade in goods"]),
        ("What is the median rent in Texas?", ["Education, rent and age"]),
    ],
)
def test_verbs_do_not_bring_other_topics(question, labels):
    assert [topic.label for topic in plan_query(question).topics] == labels


@pytest.mark.parametrize(
    "question, agency",
    [
        ("Is the US economy in recession?", "National Bureau of Economic Research"),
    ],
)
def test_an_agency_is_named_for_what_is_missing(question, agency):
    assert any(agency in gap.agency for gap in plan_query(question).not_covered)


@pytest.mark.parametrize(
    "question",
    [
        "How poor is air quality in Ohio?",
        "How many people are in poor health?",
        "What banks are in the World Bank group?",
    ],
)
def test_words_that_only_look_like_a_topic(question):
    assert not plan_query(question).topics


def test_the_closest_tools_when_nothing_matches():
    assert server.mcp
    plan = plan_query("How much do corn growers sell?")
    assert not plan.topics
    assert "ers_get_farm_finances" in [near.tool for near in plan.closest_tools]
    assert all(near.description for near in plan.closest_tools)


def test_no_closest_tools_when_the_map_or_the_words_say_nothing():
    assert server.mcp
    assert not plan_query("Who won the game?").closest_tools
    assert not plan_query("What is the unemployment rate?").closest_tools


def test_the_past_is_not_a_next_release():
    labels = [t.label for t in plan_query("When was GDP first published?").topics]
    assert "Dates of the next releases" not in labels


def test_a_quarter_is_not_a_first_estimate():
    plan = plan_query("What was the first quarter number of jobs in 2025?")
    tools = [step.tool for topic in plan.topics for step in topic.steps]
    assert "phillyfed_get_payroll_revisions" not in tools


def test_the_county_of_a_city():
    assert plain("Seattle's King County") == "Seattle, King County"
    assert plain("Queen Anne's County, Maryland") == "Queen Anne's County, Maryland"
    assert plain("jobs in Manhattan, Kansas") == "jobs in Manhattan, Kansas"
