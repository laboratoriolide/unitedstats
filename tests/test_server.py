"""What a client sees: three entry tools, and the rest through search and call."""

import asyncio

import pytest
from fastmcp import Client

from unitedstats.server import mcp


def ask(tool, **arguments):
    async def run():
        async with Client(mcp) as session:
            return await session.call_tool(tool, arguments, raise_on_error=False)

    return asyncio.run(run())


def test_three_entry_tools():
    async def run():
        async with Client(mcp) as session:
            return {t.name for t in await session.list_tools()}

    assert asyncio.run(run()) == {"plan_query", "search_tools", "call_tool"}


@pytest.mark.parametrize(
    "query, expected",
    [
        ("which census survey asks about voting", "census_search_datasets"),
        ("codebook answer codes of a variable", "census_search_variables"),
        ("when is the next CPI release", "us_get_release_calendar"),
        ("economic calendar this week", "us_get_release_calendar"),
        ("definition of a household", "us_search_docs"),
        ("methodology documentation", "us_search_docs"),
        ("inflation", "bls_get_series"),
        ("current jobless rate", "bls_get_latest"),
        ("find a series id", "bls_search_series"),
        ("R script to replicate", "reproduce_code"),
        ("trade deficit with Ecuador", "census_get_trade"),
        ("median household income", "census_get_report_table"),
        ("official poverty rate", "census_get_report_table"),
        ("people without health insurance", "census_get_report_table"),
        ("population estimates with margin of error", "census_get_acs"),
        ("poverty rate by county", "census_get_small_areas"),
        ("poorest counties", "census_get_small_areas"),
        ("rank counties by pay", "census_get_county_business"),
        ("fastest growing counties", "census_get_population"),
        ("net migration by state", "census_get_population"),
        ("find an ACS variable", "census_search_acs"),
        ("retail sales", "census_get_indicators"),
        ("housing starts", "census_get_indicators"),
        ("homeownership rate", "census_get_indicators"),
        ("is the change statistically significant", "calc_difference_test"),
        ("combined margin of error of three counties", "calc_acs_total"),
        ("wages adjusted for inflation", "calc_real_values"),
        ("debt per person", "calc_per_person"),
        ("verify the figures in my answer", "check_answer"),
        ("federal funds rate", "nyfed_get_rates"),
        ("SOFR", "nyfed_get_rates"),
        ("when did the Fed last cut rates", "nyfed_get_target_changes"),
        ("industrial production", "frb_get_series"),
        ("student loan debt", "frb_get_series"),
        ("find a consumer credit series", "frb_search_series"),
        ("10-year Treasury yield", "frb_get_series"),
        ("prime rate", "frb_get_series"),
        ("yield curve", "frb_get_series"),
        ("figure before it was revised", "us_get_vintage"),
        ("first estimate of jobs added", "phillyfed_get_payroll_revisions"),
        ("advance estimate of GDP", "phillyfed_get_gdp_revisions"),
        ("birth rate", "cdc_get_birth_rates"),
        ("opioid overdose mortality", "cdc_get_death_rates"),
        ("how many babies were born in Ohio", "cdc_get_birth_death_counts"),
        ("death toll", "cdc_get_deaths"),
        ("suicide by state", "cdc_get_state_death_rates"),
        ("leading causes of death", "cdc_get_leading_causes"),
        ("infant mortality", "cdc_get_infant_maternal_mortality"),
        ("life expectancy", "cdc_get_life_expectancy"),
        ("life expectancy by state", "cdc_get_state_life_expectancy"),
        ("obesity rate by state", "cdc_get_state_health"),
        ("how many adults smoke", "cdc_get_state_health"),
        ("diabetes by county", "cdc_get_county_health"),
        ("national debt", "treasury_get_debt"),
        ("budget deficit", "treasury_get_budget"),
        ("tariff revenue", "treasury_get_budget_breakdown"),
        ("average rate on treasury bonds", "treasury_get_interest_rates"),
        ("cost of debt service", "treasury_get_interest_expense"),
        ("federal contracts by agency", "usaspending_rank_awards"),
        ("foreign aid to Ecuador", "usaspending_get_awards"),
        ("which states get the most federal money", "usaspending_rank_awards"),
        ("home prices in Miami", "fhfa_get_house_prices"),
        ("where did home prices rise the most", "fhfa_rank_house_prices"),
        ("metro area code", "fhfa_search_places"),
        ("green cards for Ecuadorians", "dhs_get_immigration"),
        ("who became a US citizen", "dhs_get_immigration"),
        ("employment-based green cards", "dhs_get_green_card_classes"),
        ("migrants at the southwest border", "dhs_get_border_encounters"),
        ("deportations by country", "dhs_get_removals_and_returns"),
        ("people granted asylum", "dhs_get_refugees_and_asylum"),
        ("refugee admissions", "dhs_get_refugees_and_asylum"),
        ("disaster aid by state", "fema_get_disaster_totals"),
        ("which hurricanes hit Florida", "fema_search_disasters"),
        ("Medicare Advantage by county", "cms_get_medicare_enrollment"),
        ("children on Medicaid", "cms_get_medicaid_enrollment"),
        ("average tax rate by state", "irs_get_state_income"),
        ("adjusted gross income", "irs_get_state_income"),
        ("income of people leaving California", "irs_get_state_migration"),
        ("where do people moving to Texas come from", "irs_get_migration_flows"),
        ("rainfall in Texas", "noaa_get_climate"),
        ("warmest year on record", "noaa_get_climate"),
        ("hottest states", "noaa_rank_places"),
        ("drought in Texas", "usdm_get_drought"),
        ("states with the worst drought", "usdm_rank_places"),
        ("air quality in Los Angeles", "epa_get_air_quality"),
        ("most polluted cities", "epa_rank_air_quality"),
        ("biggest banks", "fdic_search_banks"),
        ("uninsured deposits of a bank", "fdic_get_bank_financials"),
        ("how many banks are there", "fdic_get_industry"),
        ("bank failures", "fdic_get_failures"),
        ("bank branches in a county", "fdic_get_local_deposits"),
        ("how many credit unions are there", "ncua_get_credit_union_totals"),
        ("largest credit unions", "ncua_search_credit_unions"),
        ("grocery prices forecast", "ers_get_food_prices"),
        ("was the food price forecast right", "ers_get_food_price_forecasts"),
        ("farm income by state", "ers_get_farm_finances"),
        ("find a farm expense series", "ers_search_farm_series"),
        ("hungry families", "ers_get_food_security"),
        ("food stamps", "fna_get_snap"),
        ("administrative cost of food stamps", "fna_get_snap_costs"),
        ("traffic deaths", "bts_get_transport"),
        ("airline passengers", "bts_get_transport"),
        ("gas prices", "bts_get_transport"),
        ("mortgage applications denied by race", "hmda_get_home_loans"),
        ("home loans in my county", "hmda_get_home_loans"),
        ("math test scores of students", "nces_get_test_scores"),
        ("states with the best schools", "nces_compare_states"),
        ("crime rate", "bjs_get_victimization"),
        ("stolen cars", "bjs_get_victimization"),
        ("violent crime since the 1990s", "bjs_get_violent_crime_trend"),
        ("victims of crime by age", "bjs_get_victimization_by_group"),
    ],
)
def test_search_finds_tools(query, expected):
    assert f"### {expected}" in ask("search_tools", query=query).content[0].text


def test_search_says_when_nothing_matches():
    assert "No tools matched" in ask("search_tools", query="zebra").content[0].text


def test_call_tool_runs_a_hidden_tool():
    result = ask("call_tool", name="bls_search_series", arguments={"query": "core cpi"})
    assert result.structured_content["matches"][0]["series_id"] == "CUSR0000SA0L1E"


def test_call_tool_reports_errors():
    assert ask("call_tool", name="nope").is_error
    result = ask("call_tool", name="bls_get_series", arguments={"series_ids": ["no!"]})
    assert result.is_error and "Not a BLS series ID" in result.content[0].text


def error(tool, **arguments):
    result = ask(tool, **arguments)
    assert result.is_error
    return result.content[0].text


def call(name, **arguments):
    return error("call_tool", name=name, arguments=arguments)


def test_wrong_arguments_are_named_in_one_line():
    assert call("bls_get_series", series=["x"]) == (
        "bls_get_series: series_ids is missing; there is no argument series. "
        "It takes: series_ids (required), start_year, end_year."
    )
    text = call("fhfa_get_house_prices", places=["TX"], index="median")
    assert "index should be 'purchase-only', 'all-transactions' or" in text
    assert "not 'median'" in text and "pydantic" not in text and "\n" not in text
    assert "question is missing" in error("plan_query")


def test_long_arguments_are_not_repeated_in_full():
    assert len(call("bls_get_series", series_ids="x" * 5000)) < 300
    assert len(call("x" * 5000)) < 300


def test_misspelled_tool_names_get_a_suggestion():
    text = call("bls_get_serie", series_ids=["CUSR0000SA0"])
    assert "Did you mean bls_get_series" in text
    assert "Try search_tools" in call("zebra")
    assert "directly" in call("search_tools", query="x")


@pytest.mark.parametrize(
    "name",
    [
        "unitedstats.bls_search_series",
        "UnitedStats:bls_search_series",
        "mcp__unitedstats__bls_search_series",
        "BLS_Search_Series",
    ],
)
def test_prefixes_and_case_in_tool_names_are_ignored(name):
    result = ask("call_tool", name=name, arguments={"query": "core cpi"})
    assert result.structured_content["matches"][0]["series_id"] == "CUSR0000SA0L1E"


def test_a_wrong_answer_from_an_agency_is_not_blamed_on_the_arguments():
    """Only the arguments' own check becomes 'It takes: ...'."""
    text = call("bls_get_series", series_ids=["no!"])
    assert "Not a BLS series ID" in text and "It takes" not in text
