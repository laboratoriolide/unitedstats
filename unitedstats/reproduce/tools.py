import asyncio
import inspect
import re
import textwrap
from collections.abc import Callable
from typing import Any, Literal

from fastmcp.tools import tool
from pydantic import ValidationError

from unitedstats.archive import store
from unitedstats.archive.pins import Pins
from unitedstats.bjs import scripts as bjs
from unitedstats.bls import scripts as bls
from unitedstats.bts import scripts as bts
from unitedstats.calc import scripts as calc
from unitedstats.cdc import health_scripts, life_scripts
from unitedstats.cdc import scripts as cdc
from unitedstats.census import scripts as census
from unitedstats.census.county_business_scripts import county_business_scripts
from unitedstats.census.indicator_scripts import indicator_scripts
from unitedstats.census.population_scripts import population_scripts
from unitedstats.census.small_area_scripts import small_area_scripts
from unitedstats.cms import scripts as cms
from unitedstats.core.errors import InvalidInput
from unitedstats.core.messages import find_name
from unitedstats.dhs import flow_scripts as dhs_flows
from unitedstats.dhs import scripts as dhs
from unitedstats.epa import scripts as epa
from unitedstats.ers import scripts as ers
from unitedstats.fdic import scripts as fdic
from unitedstats.fema import scripts as fema
from unitedstats.fhfa import scripts as fhfa
from unitedstats.fna import scripts as fna
from unitedstats.frb import scripts as frb
from unitedstats.hmda import scripts as hmda
from unitedstats.irs import scripts as irs
from unitedstats.nces import scripts as nces
from unitedstats.ncua import scripts as ncua
from unitedstats.noaa import scripts as noaa
from unitedstats.nyfed import scripts as nyfed
from unitedstats.phillyfed import scripts as phillyfed
from unitedstats.phillyfed.gdp_scripts import growth_scripts
from unitedstats.reproduce.schemas import Language, ReproductionCode, Script
from unitedstats.treasury import scripts as treasury
from unitedstats.usaspending import scripts as usaspending
from unitedstats.usdm import scripts as usdm

# Data tool -> function that takes the tool's own arguments and writes its scripts.
BUILDERS: dict[str, Callable[..., ReproductionCode]] = {
    "bls_get_series": bls.series_scripts,
    "bls_get_latest": bls.latest_scripts,
    "calc_real_values": calc.real_scripts,
    "calc_per_person": calc.per_person_scripts,
    "calc_acs_total": calc.acs_total_scripts,
    "cdc_get_birth_rates": cdc.birth_rate_scripts,
    "cdc_get_death_rates": cdc.death_rate_scripts,
    "cdc_get_infant_maternal_mortality": cdc.infant_maternal_scripts,
    "cdc_get_birth_death_counts": cdc.count_scripts,
    "cdc_get_deaths": cdc.deaths_scripts,
    "cdc_get_state_death_rates": cdc.state_rate_scripts,
    "cdc_get_leading_causes": cdc.leading_scripts,
    "cdc_get_life_expectancy": life_scripts.nation_scripts,
    "cdc_get_state_life_expectancy": life_scripts.state_scripts,
    "cdc_get_state_health": health_scripts.state_health_scripts,
    "cdc_get_county_health": health_scripts.county_health_scripts,
    "census_get_trade": census.trade_scripts,
    "census_get_acs": census.acs_scripts,
    "census_get_population": population_scripts,
    "census_get_small_areas": small_area_scripts,
    "census_get_county_business": county_business_scripts,
    "census_get_indicators": indicator_scripts,
    "cms_get_medicare_enrollment": cms.medicare_scripts,
    "cms_get_medicaid_enrollment": cms.medicaid_scripts,
    "nyfed_get_rates": nyfed.rates_scripts,
    "treasury_get_debt": treasury.debt_scripts,
    "treasury_get_budget": treasury.budget_scripts,
    "treasury_get_budget_breakdown": treasury.breakdown_scripts,
    "treasury_get_interest_rates": treasury.rates_scripts,
    "treasury_get_interest_expense": treasury.interest_scripts,
    "usaspending_get_awards": usaspending.awards_scripts,
    "usaspending_rank_awards": usaspending.rank_scripts,
    "fhfa_get_house_prices": fhfa.prices_scripts,
    "fhfa_rank_house_prices": fhfa.ranking_scripts,
    "fdic_get_bank_financials": fdic.financials_scripts,
    "fdic_get_industry": fdic.industry_scripts,
    "fdic_get_failures": fdic.failures_scripts,
    "fdic_get_local_deposits": fdic.deposits_scripts,
    "hmda_get_home_loans": hmda.home_loans_scripts,
    "ncua_get_credit_union_totals": ncua.totals_scripts,
    "frb_get_series": frb.series_scripts,
    "dhs_get_immigration": dhs.immigration_scripts,
    "dhs_get_green_card_classes": dhs.class_scripts,
    "dhs_get_border_encounters": dhs.encounter_scripts,
    "dhs_get_refugees_and_asylum": dhs_flows.protection_scripts,
    "dhs_get_removals_and_returns": dhs_flows.removals_scripts,
    "fema_get_disaster_totals": fema.totals_scripts,
    "fema_search_disasters": fema.disasters_scripts,
    "irs_get_state_income": irs.income_scripts,
    "irs_get_state_migration": irs.state_migration_scripts,
    "irs_get_migration_flows": irs.flows_scripts,
    "ers_get_food_prices": ers.prices_scripts,
    "ers_get_food_price_forecasts": ers.forecasts_scripts,
    "ers_get_farm_finances": ers.farm_scripts,
    "ers_get_food_security": ers.security_scripts,
    "fna_get_snap": fna.snap_scripts,
    "fna_get_snap_costs": fna.cost_scripts,
    "bts_get_transport": bts.transport_scripts,
    "nces_get_test_scores": nces.scores_scripts,
    "nces_compare_states": nces.states_scripts,
    "bjs_get_victimization": bjs.victimization_scripts,
    "bjs_get_violent_crime_trend": bjs.trend_scripts,
    "bjs_get_victimization_by_group": bjs.group_scripts,
    "noaa_get_climate": noaa.climate_scripts,
    "noaa_rank_places": noaa.ranking_scripts,
    "usdm_get_drought": usdm.drought_scripts,
    "usdm_rank_places": usdm.ranking_scripts,
    "epa_get_air_quality": epa.air_quality_scripts,
    "epa_rank_air_quality": epa.ranking_scripts,
    "phillyfed_get_payroll_revisions": phillyfed.revisions_scripts,
    "phillyfed_get_gdp_revisions": growth_scripts,
}


# Tools whose files the archive keeps, so their scripts can read a dated copy.
WITH_COPIES = [
    name
    for name, builder in BUILDERS.items()
    if "pins" in inspect.signature(builder).parameters
]

INSTALL = {"python": "pip install {}", "r": "install.packages(c({}))"}
# The title and the source, which every script starts with.
HEADER = re.compile(r"(?:#.*\n)+")
# The imports of a Python script, from polars on.
IMPORTS = re.compile(r"^import polars as pl\n(?:(?:import|from) .*\n)*", re.MULTILINE)
# Windows cannot write the lines polars draws around a table to a file or a pipe.
PLAIN_TABLES = """
# Draw tables with plain characters, which every computer can save to a file.
pl.Config.set_tbl_formatting("ASCII_FULL_CONDENSED")
"""


def _complete(result: ReproductionCode, script: Script, folder: str) -> Script:
    """Adds what a script needs to be used without this server: its packages, and the
    units and warnings of the figures."""
    names = script.packages
    if script.language == "r":
        packages = ", ".join(f'"{name}"' for name in names)
    else:
        packages = " ".join(names)
    lines = [f"# Packages: {INSTALL[script.language].format(packages)}", "#"]
    lines += ["# Before using the figures:"]
    for note in result.notes:
        # It also joins lines, so no text can leave the comment.
        lines += textwrap.wrap(
            note,
            88,
            initial_indent="# - ",
            subsequent_indent="#   ",
            break_long_words=False,
            break_on_hyphens=False,
        )
    header = HEADER.match(script.code)
    assert header, "a script starts with its title"
    body = script.code[header.end() :]
    if script.language == "python":
        imports = IMPORTS.search(body)
        assert imports, "a Python script imports polars"
        body = body[: imports.end()] + PLAIN_TABLES + body[imports.end() :]
    code = header[0] + "\n".join([*lines, ""]) + body
    return script.model_copy(update={"code": code.replace("data/raw", folder)})


def reproduce_code(
    tool_name: str,
    arguments: dict[str, Any],
    language: Language | Literal["all"] = "all",
    pins: Pins | None = None,
) -> ReproductionCode:
    """Writes the scripts. With `pins`, they read its dated copies."""
    name = find_name(tool_name, BUILDERS)
    if name is None:
        raise InvalidInput(
            f"No script for {tool_name!r}. Tools with scripts: {', '.join(BUILDERS)}. "
            "A census_get_report_table result links to its Excel file in provenance."
        )
    if pins and name not in WITH_COPIES:
        raise InvalidInput(
            f"No dated copies are kept of the data of {name}. as_of works with "
            f"{', '.join(WITH_COPIES)}. Without it, the script reads current figures."
        )
    more = {"pins": pins} if pins else {}
    try:
        result = BUILDERS[name](**arguments | more)
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(str(part) for part in e['loc'])}: {e['msg']}"
            for e in exc.errors()
        )
        raise InvalidInput(f"Wrong arguments for {name}: {problems}") from exc
    # A folder for each tool and date, so that no script overwrites the raw files of
    # another.
    folder = f"data/raw/{result.tool}" + (f"/{pins.day}" if pins else "")
    scripts = [
        _complete(result, script, folder)
        for script in result.scripts
        if language in ("all", script.language)
    ]
    return result.model_copy(update={"scripts": scripts})


@tool(name="reproduce_code", annotations={"readOnlyHint": True})
async def reproduce_code_tool(
    tool_name: str,
    arguments: dict[str, Any],
    language: Language | Literal["all"] = "all",
    as_of: str | None = None,
) -> ReproductionCode:
    """Get a Python or R script that fetches the same data from the agency.

    Use it to move a result into an analysis script, replicate a figure or check it
    without this server. Pass the name of the data tool and the arguments you called
    it with. The scripts need no API key. Their first lines say the packages, the units
    and the warnings of the figures. There is none for census_get_report_table,
    nyfed_get_target_changes and us_get_vintage.

    Agencies revise their figures, so a script can return others later. For figures that
    must stay the same, as in a paper, add as_of, a date such as 2026-12-23: the script
    then reads the copy this project kept of the file as it was public that day. It
    works for BLS headline series, Census trade and indicators, FHFA prices, Federal
    Reserve G.17 and G.19, NOAA state climate, and calc_real_values with those.
    us_list_archive says since when.
    """
    pins = None
    if as_of is not None:
        # The addresses in the script must work on the caller's computer.
        if store.index_location() != store.INDEX_URL:
            raise InvalidInput(
                "as_of needs the public archive, and this server reads its own copies."
            )
        pins = Pins((await store.read_index()).copies, as_of)
    return await asyncio.to_thread(reproduce_code, tool_name, arguments, language, pins)
