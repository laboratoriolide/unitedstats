"""The MCP server.

Clients see three tools: plan_query, search_tools and call_tool. Every other tool is
found with search_tools and run with call_tool, so the list stays short as agencies
are added.
"""

from base64 import b64encode
from pathlib import Path

from fastmcp import FastMCP
from mcp.types import Icon

from unitedstats.answer_check.tools import check_answer
from unitedstats.archive import tools as archive
from unitedstats.bjs import tools as bjs
from unitedstats.bls import tools as bls
from unitedstats.bts import tools as bts
from unitedstats.calc.adjust import calc_per_person, calc_real_values
from unitedstats.calc.survey import calc_acs_total
from unitedstats.calc.tools import calc_difference_test
from unitedstats.calendar import tools as calendar
from unitedstats.cdc import health_tools as cdc_health
from unitedstats.cdc import tools as cdc
from unitedstats.census import tools as census
from unitedstats.cms import tools as cms
from unitedstats.core import cache
from unitedstats.core.describe import describe_tools
from unitedstats.core.messages import ClearErrorsMiddleware
from unitedstats.core.search import ToolSearch, closest
from unitedstats.core.size import SizeLimitMiddleware
from unitedstats.core.timeouts import ToolTimeoutMiddleware
from unitedstats.dhs import flow_tools as dhs_flows
from unitedstats.dhs import tools as dhs
from unitedstats.docs import tools as docs
from unitedstats.epa import tools as epa
from unitedstats.ers import tools as ers
from unitedstats.export import files
from unitedstats.export.tools import export_excel
from unitedstats.fdic import tools as fdic
from unitedstats.fema import tools as fema
from unitedstats.fhfa import tools as fhfa
from unitedstats.fna import tools as fna
from unitedstats.frb import tools as frb
from unitedstats.hmda import tools as hmda
from unitedstats.hosting import settings
from unitedstats.irs import tools as irs
from unitedstats.nces import tools as nces
from unitedstats.ncua import tools as ncua
from unitedstats.noaa import tools as noaa
from unitedstats.nyfed import tools as nyfed
from unitedstats.phillyfed import tools as phillyfed
from unitedstats.planner.tools import plan_query
from unitedstats.reproduce.tools import reproduce_code_tool
from unitedstats.treasury import tools as treasury
from unitedstats.usaspending import tools as usaspending
from unitedstats.usdm import tools as usdm


def _logo(file: str, kind: str, size: str) -> Icon:
    """The logo inside the reply, so that a client needs no other request to show it."""
    data = b64encode((Path(__file__).parent / file).read_bytes()).decode()
    return Icon(src=f"data:{kind};base64,{data}", mime_type=kind, sizes=[size])


mcp = FastMCP(
    "UnitedStats",
    website_url="https://laboratoriolide.github.io/unitedstats-mcp/",
    icons=[
        _logo("logo.svg", "image/svg+xml", "any"),
        _logo("logo.png", "image/png", "256x256"),
    ],
    instructions=(
        "US official statistics from the Bureau of Labor Statistics (jobs, wages, "
        "prices), the Census Bureau (population, income, poverty, health insurance, "
        "trade, retail sales, construction, homeownership), the New York Fed "
        "(overnight interest rates), the "
        "Federal Reserve Board (industrial production, consumer credit, "
        "Treasury yields and other market interest rates), the Treasury "
        "(federal debt and budget), the Federal Housing Finance Agency (house "
        "prices), the CDC (births, deaths, life expectancy, and the health of adults "
        "by state and county), the Centers for Medicare & Medicaid Services (people "
        "enrolled in Medicare, Medicaid and CHIP), Homeland Security (green cards, "
        "naturalizations, border encounters, refugees, asylum, deportations), FEMA "
        "(disasters and disaster aid), the Internal Revenue Service (income, tax and "
        "moves between states, from tax returns), the FDIC (banks and bank failures), "
        "the National Credit Union Administration (credit unions), the FFIEC and CFPB "
        "(home loan applications, loans made and denial rates), USAspending.gov (federal "
        "contracts, grants and other awards), NOAA (temperature and "
        "precipitation), the U.S. Drought Monitor (drought levels), "
        "the Environmental Protection Agency (air quality by county "
        "and metro area), the USDA Economic Research Service (food prices, farm "
        "income, food insecurity), the USDA Food and Nutrition Administration "
        "(SNAP, or food stamps), the Bureau of Transportation Statistics (traffic "
        "deaths, air travel, driving, transit and fuel prices), the National "
        "Center for Education Statistics (school test scores) and the Bureau of "
        "Justice Statistics (crime, from a survey of victims). Start with "
        "plan_query: it names the calls that answer a question. search_tools finds a "
        "single tool. Run either's tools with call_tool; calling them by "
        "their own name may fail. Cite each figure with its citation and "
        "reference period, and say when it is preliminary. Give survey estimates with "
        "their margin of error, and say one rose or fell only if "
        "calc_difference_test finds it significant. Leave arithmetic to the calc_ "
        "tools: real values, amounts per person, and sums or shares of ACS "
        "estimates. Before replying, run "
        "check_answer on every figure and correct what it reports. Then offer "
        "reproduce_code, which writes a Python or R script for the same data, with "
        "as_of if later revisions must not change it, or "
        "export_excel, which puts it in a workbook. "
        "us_get_vintage gives a figure as it stood on a past date, and "
        "phillyfed_get_payroll_revisions and phillyfed_get_gdp_revisions how the number "
        "of jobs and GDP growth were revised since the 1960s. "
        "us_search_docs finds "
        "how an agency defines or measures something, in its own words. "
        "us_get_release_calendar says when the next figures come out."
    ),
)
names = []
for function in (
    plan_query,
    check_answer,
    reproduce_code_tool,
    docs.us_search_docs,
    docs.us_read_doc,
    calendar.us_get_release_calendar,
    export_excel,
    bls.bls_search_series,
    bls.bls_get_series,
    bls.bls_get_latest,
    bts.bts_get_transport,
    cdc.cdc_get_birth_rates,
    cdc.cdc_get_death_rates,
    cdc.cdc_get_infant_maternal_mortality,
    cdc.cdc_get_birth_death_counts,
    cdc.cdc_get_deaths,
    cdc.cdc_get_state_death_rates,
    cdc.cdc_get_leading_causes,
    cdc.cdc_get_life_expectancy,
    cdc.cdc_get_state_life_expectancy,
    cdc_health.cdc_get_state_health,
    cdc_health.cdc_get_county_health,
    census.census_get_trade,
    census.census_search_acs,
    census.census_get_acs,
    census.census_search_datasets,
    census.census_search_variables,
    census.census_get_report_table,
    census.census_get_population,
    census.census_get_small_areas,
    census.census_get_county_business,
    census.census_search_indicators,
    census.census_get_indicators,
    cms.cms_get_medicare_enrollment,
    cms.cms_get_medicaid_enrollment,
    calc_difference_test,
    calc_acs_total,
    calc_real_values,
    calc_per_person,
    nyfed.nyfed_get_rates,
    nyfed.nyfed_get_target_changes,
    treasury.treasury_get_debt,
    treasury.treasury_get_budget,
    treasury.treasury_get_budget_breakdown,
    treasury.treasury_get_interest_rates,
    treasury.treasury_get_interest_expense,
    usaspending.usaspending_get_awards,
    usaspending.usaspending_rank_awards,
    fhfa.fhfa_search_places,
    fhfa.fhfa_get_house_prices,
    fhfa.fhfa_rank_house_prices,
    fdic.fdic_search_banks,
    fdic.fdic_get_bank_financials,
    fdic.fdic_get_industry,
    fdic.fdic_get_failures,
    fdic.fdic_get_local_deposits,
    hmda.hmda_get_home_loans,
    ncua.ncua_get_credit_union_totals,
    ncua.ncua_search_credit_unions,
    frb.frb_search_series,
    frb.frb_get_series,
    dhs.dhs_get_immigration,
    dhs.dhs_get_green_card_classes,
    dhs.dhs_get_border_encounters,
    dhs_flows.dhs_get_refugees_and_asylum,
    dhs_flows.dhs_get_removals_and_returns,
    fema.fema_get_disaster_totals,
    fema.fema_search_disasters,
    irs.irs_get_state_income,
    irs.irs_get_state_migration,
    irs.irs_get_migration_flows,
    ers.ers_get_food_prices,
    ers.ers_get_food_price_forecasts,
    ers.ers_search_farm_series,
    ers.ers_get_farm_finances,
    ers.ers_get_food_security,
    fna.fna_get_snap,
    fna.fna_get_snap_costs,
    nces.nces_get_test_scores,
    nces.nces_compare_states,
    bjs.bjs_get_victimization,
    bjs.bjs_get_violent_crime_trend,
    bjs.bjs_get_victimization_by_group,
    noaa.noaa_get_climate,
    noaa.noaa_rank_places,
    usdm.usdm_get_drought,
    usdm.usdm_rank_places,
    epa.epa_get_air_quality,
    epa.epa_rank_air_quality,
    phillyfed.phillyfed_get_payroll_revisions,
    phillyfed.phillyfed_get_gdp_revisions,
    archive.us_list_archive,
    archive.us_get_vintage,
):
    added = mcp.add_tool(function)
    names.append(added.name)
    if function not in (plan_query, check_answer, reproduce_code_tool, export_excel):
        closest.tools.append(added)
mcp.add_middleware(ClearErrorsMiddleware(names))
mcp.add_transform(
    ToolSearch(
        always_visible=["plan_query"],
        search_result_serializer=describe_tools,
    )
)


def main() -> None:
    chosen = settings.read()
    cache.set_limit(chosen.cache_mb)
    files.folder, files.public_url = chosen.export_dir, chosen.public_url
    can_export = chosen.transport == "http" or chosen.export_dir is not None
    mcp.add_middleware(SizeLimitMiddleware(chosen.max_answer_kb, can_export))
    mcp.add_middleware(ToolTimeoutMiddleware(chosen.tool_timeout))
    if chosen.transport == "stdio":
        mcp.run()
    else:
        from unitedstats.hosting.app import serve

        serve(mcp, chosen)
