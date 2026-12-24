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
        ("inflation", "bls_get_series"),
        ("current jobless rate", "bls_get_latest"),
        ("find a series id", "bls_search_series"),
        ("R script to replicate", "reproduce_code"),
        ("trade deficit with Ecuador", "census_get_trade"),
        ("median household income", "census_get_report_table"),
        ("population estimates with margin of error", "census_get_acs"),
        ("fastest growing counties", "census_get_population"),
        ("net migration by state", "census_get_population"),
        ("find an ACS variable", "census_search_acs"),
        ("is the change statistically significant", "calc_difference_test"),
        ("verify the figures in my answer", "check_answer"),
        ("federal funds rate", "nyfed_get_rates"),
        ("SOFR", "nyfed_get_rates"),
        ("when did the Fed last cut rates", "nyfed_get_target_changes"),
        ("industrial production", "frb_get_series"),
        ("student loan debt", "frb_get_series"),
        ("find a consumer credit series", "frb_search_series"),
        ("figure before it was revised", "us_get_vintage"),
        ("birth rate", "cdc_get_birth_rates"),
        ("opioid overdose mortality", "cdc_get_death_rates"),
        ("how many babies were born in Ohio", "cdc_get_birth_death_counts"),
        ("death toll", "cdc_get_deaths"),
        ("suicide by state", "cdc_get_state_death_rates"),
        ("leading causes of death", "cdc_get_leading_causes"),
        ("infant mortality", "cdc_get_infant_maternal_mortality"),
        ("national debt", "treasury_get_debt"),
        ("budget deficit", "treasury_get_budget"),
        ("tariff revenue", "treasury_get_budget_breakdown"),
        ("average rate on treasury bonds", "treasury_get_interest_rates"),
        ("cost of debt service", "treasury_get_interest_expense"),
        ("home prices in Miami", "fhfa_get_house_prices"),
        ("where did home prices rise the most", "fhfa_rank_house_prices"),
        ("metro area code", "fhfa_search_places"),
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
